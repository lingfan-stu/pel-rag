"""Audit the saved collection and export supplementary numeric source fields."""
import csv
import json
import sys
from collections import Counter, defaultdict

from process_collection import ROOT, write_csv


def main():
    data = json.loads((ROOT / 'raw/pel_history_raw.json').read_text(encoding='utf-8'))
    with (ROOT / 'exports/player_stats_long.csv').open(encoding='utf-8-sig') as handle:
        stats = list(csv.DictReader(handle))
    index = {(r['event_key'], r['metric_code'], r['player_label']): r for r in stats}
    # References were read directly from the logged-in site's rendered leaderboard
    # during the earlier browser verification in this conversation.
    references = [
        ('浙江RSG・Order', 291), ('苏州Tianba・青稚', 277), ('深圳STE・野猫', 276),
        ('北京JDG・Paraboy', 274), ('江西TJB・白小纯', 272), ('广州TT・派大兴', 271),
        ('深圳4AM・mingskr', 266), ('浙江Crab・北斋', 265), ('青岛HHG・诚c', 254),
        ('广州TC・Alan', 253), ('北京WBG・珊志', 250), ('南京LTG・魏无羡', 236),
        ('杭州LGD・凌杀', 226), ('浙江RSG・挽风', 225), ('青岛HHG・格子', 221),
        ('北京WBG・Suk', 213), ('北京JDG・导师', 212), ('广州TT・阿杰', 212),
        ('福州NV・77H', 208), ('浙江RSG・无痕', 205)
    ]
    checks = []
    for name, value in references:
        record = index.get(('2026PEL_S2', 'general_knockdown_num', name))
        checks.append({'event_key': '2026PEL_S2', 'metric_code': 'general_knockdown_num',
                       'player_label': name, 'expected_display': str(value),
                       'actual_display': record['display_value'] if record else '',
                       'passed': bool(record and float(record['raw_value']) == value),
                       'reference': 'earlier rendered official leaderboard observation in this conversation'})
    for code, expected in [
        ('avg_hurt_to_people', [('Paraboy', 299.82), ('导师', 272.15), ('咚咚', 232.11), ('苏楠', 207.41), ('小雾', 126.40)]),
        ('avg_kill_num', [('导师', 1.22), ('咚咚', 1.15), ('Paraboy', 1.02), ('苏楠', 0.83), ('小雾', 0)])
    ]:
        for name, value in expected:
            record = index.get(('2026PEL_S1', code, '北京JDG・' + name))
            checks.append({'event_key': '2026PEL_S1', 'metric_code': code, 'player_label': '北京JDG・' + name,
                           'expected_display': str(value), 'actual_display': record['display_value'] if record else '',
                           'passed': bool(record and abs(float(record['display_value']) - value) < 0.00001),
                           'reference': 'earlier rendered official leaderboard observation in this conversation'})
    write_csv(ROOT / 'exports/ui_sample_validation.csv', checks, list(checks[0]))
    source_records = {}
    conflicts = []
    field_counts = Counter()
    event_names = {e['league_id']: e['league_name'] for e in data['catalog']['events']}
    for page in data['pages']:
        event_id = page['parameters']['sLeagueId']
        for item in page['data']['data']:
            for field, value in item.items():
                if field in ('rank', 'rank2') or not isinstance(value, (int, float)):
                    continue
                key = (event_id, str(item['user_id']), field)
                if key in source_records:
                    if source_records[key]['raw_value'] != value:
                        conflicts.append({'event_key': event_id, 'source_player_id': key[1], 'field': field,
                                          'first_value': source_records[key]['raw_value'], 'other_value': value,
                                          'source_sort': page['parameters']['sSort']})
                    continue
                source_records[key] = {'event_key': event_id, 'event_label': event_names[event_id],
                                       'source_player_id': key[1], 'player_label': item['player_name'],
                                       'source_team_id': item['team_info']['team_id'],
                                       'field': field, 'raw_value': value, 'source_sort': page['parameters']['sSort'],
                                       'collected_at': page['collected_at'], 'source_url': data['catalog']['source_url']}
                field_counts[field] += 1
    write_csv(ROOT / 'exports/player_stats_all_source_fields.csv', source_records.values(), list(next(iter(source_records.values()))))
    write_csv(ROOT / 'exports/source_field_conflicts.csv', conflicts, ['event_key', 'source_player_id', 'field', 'first_value', 'other_value', 'source_sort'])
    ui_fields = {'kd' if m['key'] == 'avg_kd' else m['key']: m['name'] for m in data['catalog']['metrics']}
    fields = [{'field': key, 'official_ui_metric': key in ui_fields, 'ui_label': ui_fields.get(key, ''),
               'record_count': field_counts[key], 'units': 'raw source units; see metric dictionary for converted UI metrics'} for key in sorted(field_counts)]
    write_csv(ROOT / 'config/source_fields.csv', fields, list(fields[0]))
    # Compare populations and repeated field values against independently sorted results.
    population = defaultdict(set)
    for row in stats:
        population[(row['event_key'], row['metric_code'])].add(row['source_player_id'])
    evidence = []
    for event_id in sorted({r['event_key'] for r in stats}):
        sets = [s for (event, _), s in population.items() if event == event_id]
        evidence.append({'event_key': event_id, 'metric_count': len(sets),
                         'min_player_count': min(map(len, sets)), 'max_player_count': max(map(len, sets)),
                         'same_player_population': all(s == sets[0] for s in sets)})
    write_csv(ROOT / 'exports/population_validation.csv', evidence, list(evidence[0]))
    summary = {'ui_sample_checks': len(checks), 'ui_samples_passed': sum(c['passed'] for c in checks),
               'source_numeric_fields': len(field_counts), 'source_numeric_records': len(source_records),
               'source_field_conflicts': len(conflicts), 'seasons_same_population': sum(e['same_player_population'] for e in evidence)}
    (ROOT / 'exports/audit_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
