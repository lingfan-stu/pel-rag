"""Normalize browser exports while retaining source values and task coverage."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'https://gp.qq.com/act/a20210207match_data/player_rank.html'


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def metric_value(metric, raw):
    if raw is None or raw == '':
        return None, '', 'missing', ''
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, str(raw), 'invalid', ''
    if not math.isfinite(value):
        return None, str(raw), 'invalid', ''
    code = metric['key']
    if code in ('avg_survive_time', 'min_survive_time'):
        return value / 1000, f'{int(value / 60000)}m{int(value / 1000) % 60}s', 'present', 'seconds'
    if code in ('avg_move_distance', 'avg_drive_distance', 'max_farthest_kill_distance'):
        return value / 100, f'{value / 100:.2f}m', 'present', 'meters'
    if str(metric['dimension']) == '2' and str(metric['category']) == '0' and code not in ('kd', 'avg_kd'):
        return value * 100, f'{math.floor(value * 10000 + 0.5) / 100:g}%', 'present', 'percent'
    display = f'{value:.2f}' if (code.startswith('avg_') or code == 'kd') and value else str(raw)
    return value, display, 'present', 'source_numeric'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('exports', nargs='+', type=Path)
    args = parser.parse_args()
    batches = [json.loads(path.read_text(encoding='utf-8-sig')) for path in args.exports]
    catalog = batches[-1]['catalog']
    events = {str(e['league_id']): e for e in catalog['events']}
    metrics = {m['key']: m for m in catalog['metrics']}
    tasks = {}
    pages_by_task = defaultdict(list)
    verification = defaultdict(list)
    for batch in batches:
        for task in batch['tasks']:
            tasks[task['task_key']] = task
        for page in batch['pages']:
            pages_by_task[page['task_key']].append(page)
        for page in batch.get('verification', []):
            verification[page['task_key']].append(page)
    rows = []
    coverage = []
    issues = []
    for task_key, task in sorted(tasks.items()):
        event = events[task['event_id']]
        metric = metrics[task['metric']]
        metric_field = 'kd' if metric['key'] == 'avg_kd' else metric['key']
        pages = {}
        for page in pages_by_task[task_key]:
            pages[page['parameters']['iPageNum']] = page
        reference_key = task['event_id'] + '/avg_kill_num'
        reference_pages = {}
        for page in pages_by_task.get(reference_key, []):
            reference_pages[page['parameters']['iPageNum']] = page
        reference_complete = bool(reference_pages and tasks[reference_key]['status'] == 'success'
                                  and int(reference_pages[max(reference_pages)]['data'].get('next', -1)) == 0)
        reference_rows = {str(r['user_id']): r for p in reference_pages.values() for r in p['data']['data']}
        original_ids = {str(r['user_id']) for p in pages.values() for r in p['data']['data']}
        recovered = []
        if metric['key'] == 'general_kill_num' and reference_complete:
            recovered = [r for uid, r in reference_rows.items() if uid not in original_ids and metric_field in r]
        seen_ids = set()
        seen_values = {}
        previous = object()
        previous_rank = None
        missing = 0
        record_pages = [(number, page, False) for number, page in sorted(pages.items())]
        if recovered:
            recovery_page = {'parameters': {'sSort': 'avg_kill_num'}, 'data': {'data': recovered},
                             'collected_at': max(p['collected_at'] for p in reference_pages.values())}
            record_pages.append((None, recovery_page, True))
        for number, page, is_recovery in record_pages:
            for item in page['data']['data']:
                identity = str(item['user_id'])
                raw = item.get(metric_field)
                if identity in seen_ids:
                    issue = 'identical_duplicate_removed' if seen_values[identity] == raw else 'conflicting_duplicate'
                    issues.append({'task_key': task_key, 'issue': issue, 'detail': identity})
                    continue
                seen_ids.add(identity)
                seen_values[identity] = raw
                value, display, status, unit = metric_value(metric, raw)
                missing += status != 'present'
                api_rank = None if is_recovery else item.get('rank2', item.get('rank'))
                official_rank = None if is_recovery else (previous_rank if raw == previous else api_rank)
                previous, previous_rank = raw, official_rank
                team = item.get('team_info') or {}
                rows.append({
                    'event_key': task['event_id'], 'event_label': event['league_name'],
                    'data_dimension': metric['dimension'], 'category': metric['category'],
                    'metric_code': metric['key'], 'metric_label': metric['name'],
                    'source_sort': page['parameters']['sSort'],
                    'recovered_from_related_response': is_recovery,
                    'scope_key': 'all_teams', 'page_no': number,
                    'source_player_id': identity, 'player_label': item['player_name'],
                    'player_nickname': item.get('user_nickname', ''),
                    'source_team_id': team.get('team_id', ''), 'team_label': team.get('team_name', ''),
                    'official_rank': official_rank, 'api_rank': api_rank,
                    'raw_value': raw, 'normalized_value': value,
                    'normalized_unit': unit, 'display_value': display, 'value_status': status,
                    'source_url': SOURCE, 'collected_at': page['collected_at'],
                    'run_id': task['started_at'], 'raw_file': f'raw/tasks/{task["event_id"]}/{metric["key"]}.json'
                })
        status = task['status']
        ordered = sorted(pages)
        verification_note = ''
        if recovered:
            status = 'success_recovered_related_response'
            verification_note = f'{len(recovered)} missing total-kill records recovered from complete avg_kill_num response; their official ranks remain blank'
        if metric['key'] == 'avg_kd' and reference_complete:
            matching = set(seen_values) == set(reference_rows) and all(seen_values[uid] == reference_rows[uid].get('kd') for uid in seen_values)
            empty_after_bulk = any(not page['data']['data'] for number, page in pages.items() if number > 1)
            if matching and empty_after_bulk:
                status = 'success_verified_cross_metric'
                verification_note = 'KD next flag remains 1; empty following page and all player IDs/KD values verified against complete avg_kill_num response'
        if metric['key'] == 'avg_kd' and pages and verification[task_key]:
            checks = verification[task_key]
            count = len(pages[1]['data']['data'])
            tail_page = math.ceil(count / 20)
            tail = [p for p in checks if p['parameters']['iPageNum'] == tail_page]
            terminal = [p for p in checks if p['parameters']['iPageNum'] == tail_page + 1]
            compatible = all(str(r['user_id']) in seen_values and seen_values[str(r['user_id'])] == r.get('kd')
                             for p in checks for r in p['data']['data'])
            tail_present = bool(tail and tail[-1]['data']['data'])
            empty_terminal = bool(terminal and not terminal[-1]['data']['data'])
            if compatible and tail_present and empty_terminal:
                status = 'success_verified_terminal'
                verification_note = 'KD next flag remains 1; standard-size tail and empty following page verified'
        if status in ('success', 'verified_empty'):
            if ordered != list(range(1, len(ordered) + 1)) or not pages or int(pages[ordered[-1]]['data'].get('next', -1)) == 1:
                status = 'incomplete'
                issues.append({'task_key': task_key, 'issue': 'pagination_incomplete', 'detail': str(ordered)})
        path = ROOT / 'raw' / 'tasks' / task['event_id'] / (metric['key'] + '.json')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'task': task, 'pages': list(pages.values()), 'verification': verification[task_key],
                                    'recovery_source_task': reference_key if recovered else None,
                                    'recovered_records': recovered}, ensure_ascii=False), encoding='utf-8')
        coverage.append({'event_key': task['event_id'], 'event_label': event['league_name'],
                         'metric_code': metric['key'], 'metric_label': metric['name'],
                         'status': status, 'page_count': len(pages), 'player_count': len(seen_ids),
                         'missing_value_count': missing,
                         'error': '' if status.startswith('success') else task.get('error', ''),
                         'verification_note': verification_note})
    for event in catalog['events']:
        name = event['league_name']
        event['target_pel'] = event.get('league_type') == 'PEL' and 'PEL' in event['league_id'] and not any(k in name for k in ('杯', '测试', '资格', '全球', '邀请'))
    by_task = defaultdict(list)
    for row in rows:
        by_task[(row['event_key'], row['metric_code'])].append(row)
    for group in by_task.values():
        ordered_values = sorted({r['normalized_value'] for r in group if r['normalized_value'] is not None}, reverse=True)
        ranks = {value: 1 + sum(r['normalized_value'] > value for r in group if r['normalized_value'] is not None) for value in ordered_values}
        for row in group:
            row['calculated_rank_desc'] = ranks.get(row['normalized_value'])
    write_csv(ROOT / 'config/events.csv', catalog['events'], list(catalog['events'][0]))
    write_csv(ROOT / 'config/metrics.csv', catalog['metrics'], ['key', 'name', 'dimension', 'category'])
    write_csv(ROOT / 'config/teams.csv', catalog['teams'], list(catalog['teams'][0]))
    fields = list(rows[0]) if rows else ['event_key', 'metric_code', 'source_player_id', 'raw_value']
    write_csv(ROOT / 'exports/player_stats_long.csv', rows, fields)
    write_csv(ROOT / 'exports/coverage.csv', coverage, ['event_key', 'event_label', 'metric_code', 'metric_label', 'status', 'page_count', 'player_count', 'missing_value_count', 'error', 'verification_note'])
    write_csv(ROOT / 'exports/quality_issues.csv', issues, ['task_key', 'issue', 'detail'])
    for event in catalog['events']:
        if event['target_pel']:
            subset = [r for r in rows if r['event_key'] == event['league_id']]
            write_csv(ROOT / 'exports/by_event' / f'{event["league_id"]}.csv', subset, fields)
    wide = {}
    for row in rows:
        key = (row['event_key'], row['source_player_id'], row['source_team_id'])
        record = wide.setdefault(key, {k: row[k] for k in ('event_key', 'event_label', 'source_player_id', 'player_label', 'player_nickname', 'source_team_id', 'team_label')})
        record[row['metric_code']] = row['normalized_value']
    wide_fields = ['event_key', 'event_label', 'source_player_id', 'player_label', 'player_nickname', 'source_team_id', 'team_label'] + list(metrics)
    write_csv(ROOT / 'exports/player_season_wide.csv', wide.values(), wide_fields)
    write_csv(ROOT / 'exports/player_event_roster.csv', wide.values(), wide_fields[:7])
    matrix = defaultdict(dict)
    for task in coverage:
        matrix[task['event_key']].update(event_key=task['event_key'], event_label=task['event_label'])
        matrix[task['event_key']][task['metric_code']] = task['status']
    write_csv(ROOT / 'exports/coverage_matrix.csv', matrix.values(), ['event_key', 'event_label'] + list(metrics))
    quality = []
    grouped = defaultdict(list)
    for row in rows:
        grouped[(row['event_key'], row['metric_code'])].append(row)
    for (event_id, code), group in grouped.items():
        present = [r['normalized_value'] for r in group if r['value_status'] == 'present']
        quality.append({'event_key': event_id, 'metric_code': code, 'records': len(group),
                        'missing': len(group) - len(present), 'zero_values': sum(v == 0 for v in present),
                        'all_zero': bool(present) and all(v == 0 for v in present)})
    write_csv(ROOT / 'exports/metric_quality.csv', quality, ['event_key', 'metric_code', 'records', 'missing', 'zero_values', 'all_zero'])
    summary = {
        'catalog_events': len(events), 'target_pel_events': sum(e['target_pel'] for e in catalog['events']),
        'catalog_metrics': len(metrics), 'expected_tasks': sum(e['target_pel'] for e in catalog['events']) * len(metrics),
        'tasks': len(coverage), 'task_status': dict(Counter(t['status'] for t in coverage)),
        'stat_rows': len(rows), 'unique_source_player_ids': len({r['source_player_id'] for r in rows}),
        'player_event_pairs': len({(r['source_player_id'], r['event_key']) for r in rows}),
        'missing_values': sum(r['value_status'] != 'present' for r in rows), 'issues': len(issues)
    }
    (ROOT / 'exports/summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
