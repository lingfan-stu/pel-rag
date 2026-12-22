"""Validate and atomically import the collected PEL data. Uses Python stdlib only."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import shutil
import unicodedata
from collections import defaultdict

from database import ROOT, DEFAULT_DB, connect, init_database

VERSION = '1.0'


def clean(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).split())


def normalized(value):
    return clean(value).casefold()


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def integer(value):
    return int(value) if value not in ('', None) else None


def metric_definition(row):
    code = row['key']
    field = 'kd' if code == 'avg_kd' else code
    multiplier, raw_unit, unit = 1, 'source_numeric', 'count'
    numerator, denominator = None, None
    if code in ('avg_kd',):
        unit, raw_unit = 'ratio', 'ratio'
        rule, numerator, denominator = 'ratio_requires_components', 'general_kill_num', 'deaths_unavailable'
    elif row['dimension'] == '2' and row['category'] == '0':
        multiplier, raw_unit, unit = 100, 'fraction', 'percent'
        rule = 'ratio_requires_components'
    elif code.startswith('avg_'):
        unit = 'count_per_match'
        rule, numerator, denominator = 'weighted_mean_requires_appearances', code.replace('avg_', 'general_', 1), 'appearances'
    elif code.startswith('max_'):
        rule = 'max'
    elif code.startswith('min_'):
        rule = 'min'
    else:
        rule = 'sum_disjoint_compatible_scopes'
    if code.endswith('_time'):
        multiplier, raw_unit, unit = 0.001, 'milliseconds', 'seconds'
    elif code in ('avg_move_distance', 'avg_drive_distance', 'max_farthest_kill_distance'):
        multiplier, raw_unit, unit = 0.01, 'centimeters', 'meters'
    elif 'hurt_to_people' in code:
        unit = 'damage_points_per_match' if code.startswith('avg_') else 'damage_points'
    caveat = '跨赛季计算须核对赛事统计范围和规则版本。'
    if rule.startswith(('ratio_', 'weighted_')):
        caveat += '独立出场数或比率分母尚未取得，保存赛季公布值。'
    return dict(metric_id=code, name=clean(row['name']), dimension=row['dimension'], category=row['category'],
                raw_field=field, raw_unit=raw_unit, normalized_unit=unit, multiplier=multiplier,
                source_sort_direction='source_published', aggregation_rule=rule,
                numerator_field=numerator, denominator_field=denominator,
                definition=f'官方选手排行榜指标「{clean(row["name"])}」，赛季汇总、全部战队范围。', caveat=caveat)


def upsert(connection, table, record, keys):
    columns = list(record)
    updates = [f'{column}=excluded.{column}' for column in columns if column not in keys]
    conflict = ','.join(keys)
    sql = (f'INSERT INTO {table} ({",".join(columns)}) VALUES ({",".join("?" for _ in columns)}) '
           f'ON CONFLICT({conflict}) DO ' + ('UPDATE SET ' + ','.join(updates) if updates else 'NOTHING'))
    connection.execute(sql, [record[column] for column in columns])


def load_inputs():
    paths = {name: ROOT / name for name in (
        'config/events.csv', 'config/metrics.csv', 'config/source_fields.csv',
        'exports/player_stats_long.csv', 'exports/player_event_roster.csv',
        'exports/player_stats_all_source_fields.csv', 'exports/coverage.csv',
        'exports/metric_quality.csv', 'exports/quality_issues.csv')}
    data = {name: read_csv(path) for name, path in paths.items()}
    metrics = {r['key']: metric_definition(r) for r in data['config/metrics.csv']}
    events = {r['league_id']: r for r in data['config/events.csv']}
    roster = {(r['event_key'], r['source_player_id'], r['source_team_id']): r for r in data['exports/player_event_roster.csv']}
    stats = data['exports/player_stats_long.csv']
    if not stats or len(roster) != len(data['exports/player_event_roster.csv']):
        raise ValueError('Empty statistics or duplicate roster keys')
    targets = {key for key, row in events.items() if row['target_pel'].lower() == 'true'}
    coverage = {(r['event_key'], r['metric_code']): r for r in data['exports/coverage.csv']}
    expected = {(event, metric) for event in targets for metric in metrics}
    if set(coverage) != expected or len(coverage) != len(data['exports/coverage.csv']):
        raise ValueError('Coverage grid must contain exactly every target event and metric')
    if any(not row['status'].startswith('success') for row in coverage.values()):
        raise ValueError('Unresolved collection tasks remain')
    seen = set()
    populations = defaultdict(set)
    for row in stats:
        event, uid, team, metric = row['event_key'], row['source_player_id'], row['source_team_id'], row['metric_code']
        key = (event, uid, team, metric)
        if event not in targets or metric not in metrics or (event, uid, team) not in roster or key in seen:
            raise ValueError(f'Invalid or duplicate statistic key {key}')
        if row['scope_key'] != 'all_teams':
            raise ValueError('This dataset importer expects season/all_teams scope')
        seen.add(key)
        populations[(event, metric)].add(uid)
        definition = metrics[metric]
        if row['value_status'] == 'present':
            value = float(row['raw_value'])
            normalized_value = float(row['normalized_value'])
            if not math.isfinite(value) or value < 0 or not math.isclose(value * definition['multiplier'], normalized_value, rel_tol=1e-10, abs_tol=1e-8):
                raise ValueError(f'Invalid numeric conversion {key}')
        elif row['value_status'] != 'missing' or row['normalized_value']:
            raise ValueError(f'Invalid missing-value representation {key}')
        if row['recovered_from_related_response'] == 'True' and row['official_rank']:
            raise ValueError(f'Recovered record has unsupported official rank {key}')
        r = roster[(event, uid, team)]
        if clean(row['player_label']) != clean(r['player_label']) or clean(row['team_label']) != clean(r['team_label']):
            raise ValueError(f'Conflicting roster labels {key}')
    for key, row in coverage.items():
        if len(populations[key]) != int(row['player_count']):
            raise ValueError(f'Coverage row-count mismatch {key}')
    for event in targets:
        sets = [populations[(event, metric)] for metric in metrics]
        if any(s != sets[0] for s in sets):
            raise ValueError(f'Metric population mismatch {event}')
    extra_seen = set()
    known_fields = {r['field'] for r in data['config/source_fields.csv']}
    for row in data['exports/player_stats_all_source_fields.csv']:
        key = (row['event_key'], row['source_player_id'], row['source_team_id'], row['field'])
        if key in extra_seen or key[:3] not in roster or row['field'] not in known_fields:
            raise ValueError(f'Invalid supplementary source record {key}')
        value = float(row['raw_value'])
        if not math.isfinite(value):
            raise ValueError(f'Invalid supplementary source value {key}')
        extra_seen.add(key)
    overrides_path = ROOT / 'config/player_identity_overrides.csv'
    overrides = read_csv(overrides_path) if overrides_path.exists() else []
    ids = {row['source_player_id'] for row in roster.values()}
    identities = {uid: uid for uid in ids}
    evidence = {uid: 'Official user_id in archived responses' for uid in ids}
    for row in overrides:
        if row['decision'] != 'confirmed':
            continue
        uid, target = row['source_player_id'], row['canonical_source_player_id']
        if uid not in ids or target not in ids or not row['evidence'].strip():
            raise ValueError('Identity override requires existing IDs and evidence')
        identities[uid], evidence[uid] = target, row['evidence']
    for uid in ids:
        chain = set()
        target = uid
        while identities[target] != target:
            if target in chain:
                raise ValueError('Cyclic identity overrides')
            chain.add(target)
            target = identities[target]
        identities[uid] = target
    raw_paths = {row['raw_file'] for row in stats}
    hashes = {name: digest(path) for name, path in paths.items()}
    for name in sorted(raw_paths):
        path = (ROOT / name).resolve()
        path.relative_to(ROOT)
        hashes[name] = digest(path)
    for path in (Path(__file__), ROOT / 'schema.sql', ROOT / 'database.py', overrides_path):
        if path.exists():
            hashes[str(path.relative_to(ROOT))] = digest(path)
    fingerprint = hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
    return data, metrics, events, roster, coverage, identities, evidence, hashes, fingerprint


def import_data(db_path=DEFAULT_DB):
    data, metrics, events, roster, coverage, identities, evidence, hashes, fingerprint = load_inputs()
    init_database(db_path)
    now = datetime.now(timezone.utc).isoformat()
    with connect(db_path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        try:
            prior = connection.execute('SELECT run_id FROM import_runs WHERE fingerprint=? AND completed_at IS NOT NULL', (fingerprint,)).fetchone()
            if prior:
                connection.rollback()
                return {'status': 'unchanged', 'run_id': prior['run_id'], 'fingerprint': fingerprint}
            run_id = connection.execute('INSERT INTO import_runs(fingerprint,started_at) VALUES(?,?)', (fingerprint, now)).lastrowid
            for event in events.values():
                upsert(connection, 'events', dict(event_id=event['league_id'], source_event_id=event['league_id'],
                       name=clean(event['league_name']), year=int(event['year']), season=event['season'],
                       event_type=event['league_type'], starts_at=event['start_time'], ends_at=event['end_time'],
                       is_target=int(event['target_pel'].lower() == 'true')), ['event_id'])
            for metric in metrics.values():
                upsert(connection, 'metrics', metric, ['metric_id'])
            for field in data['config/source_fields.csv']:
                ui_metric = next((m['metric_id'] for m in metrics.values() if m['raw_field'] == field['field']), None)
                upsert(connection, 'source_fields', dict(field_id=field['field'], ui_metric_id=ui_metric,
                       description=field['ui_label'] or field['field'], unit='raw_source_unit'), ['field_id'])
            source_ids = {}
            timestamp = {row['raw_file']: row['collected_at'] for row in data['exports/player_stats_long.csv']}
            for task_key, task in coverage.items():
                event, metric = task_key
                raw_path = f'raw/tasks/{event}/{metric}.json'
                raw_task = json.loads((ROOT / raw_path).read_text(encoding='utf-8'))['task']
                source = dict(url='https://gp.qq.com/act/a20210207match_data/player_rank.html',
                              title=f'{events[event]["league_name"]} / {metrics[metric]["name"]}',
                              collected_at=timestamp[raw_path], raw_path=raw_path, content_sha256=hashes[raw_path])
                connection.execute('INSERT OR IGNORE INTO sources(url,title,collected_at,raw_path,content_sha256) VALUES(:url,:title,:collected_at,:raw_path,:content_sha256)', source)
                source_id = connection.execute('SELECT source_id FROM sources WHERE url=? AND raw_path=? AND content_sha256=?',
                                               (source['url'], raw_path, hashes[raw_path])).fetchone()[0]
                snapshot_path = f'storage/source_snapshots/{hashes[raw_path]}.json'
                snapshot = ROOT / snapshot_path
                snapshot.parent.mkdir(parents=True, exist_ok=True)
                if not snapshot.exists():
                    shutil.copyfile(ROOT / raw_path, snapshot)
                if digest(snapshot) != hashes[raw_path]:
                    raise ValueError(f'Source snapshot checksum mismatch {raw_path}')
                upsert(connection, 'source_snapshots', dict(source_id=source_id, snapshot_path=snapshot_path,
                       content_sha256=hashes[raw_path]), ['source_id'])
                source_ids[task_key] = source_id
                scope_id = event + ':season:all_teams'
                upsert(connection, 'scopes', dict(scope_id=scope_id, event_id=event, grain='season', team_filter='all_teams'), ['scope_id'])
                upsert(connection, 'collection_tasks', dict(task_id=event + '/' + metric, event_id=event, scope_id=scope_id,
                       metric_id=metric, source_id=source_id, status=task['status'], source_status=raw_task['status'],
                       page_count=int(task['page_count']), player_count=int(task['player_count']), missing_count=int(task['missing_value_count']),
                       note=task['verification_note']), ['task_id'])
            ordered_roster = sorted(roster.values(), key=lambda row: (events[row['event_key']]['start_time'], row['event_key']))
            latest_players, latest_teams = {}, {}
            for row in ordered_roster:
                latest_players[identities[row['source_player_id']]] = clean(row['player_nickname'])
                latest_teams[row['source_team_id']] = clean(row['team_label'])
            for uid, name in latest_players.items():
                upsert(connection, 'players', dict(player_id=uid, source_player_id=uid, display_name=name, identity_status='source_id_linked'), ['player_id'])
            for uid, canonical in identities.items():
                upsert(connection, 'player_identifiers', dict(source_player_id=uid, player_id=canonical,
                       decision='confirmed_override' if uid != canonical else 'official_source_id', evidence=evidence[uid]), ['source_player_id'])
            for tid, name in latest_teams.items():
                upsert(connection, 'teams', dict(team_id=tid, source_team_id=tid, display_name=name), ['team_id'])
            for row in ordered_roster:
                event, uid, tid = row['event_key'], row['source_player_id'], row['source_team_id']
                source_id = source_ids[(event, 'avg_kill_num')]
                upsert(connection, 'rosters', dict(event_id=event, source_player_id=uid, player_id=identities[uid], team_id=tid,
                       registered_name=clean(row['player_label']), nickname=clean(row['player_nickname']), source_id=source_id,
                       is_active=1), ['event_id', 'source_player_id', 'team_id'])
                for alias in {clean(row['player_nickname']), clean(row['player_label'])}:
                    upsert(connection, 'player_aliases', dict(player_id=identities[uid], source_player_id=uid, event_id=event,
                           alias=alias, alias_normalized=normalized(alias), source_id=source_id, review_status='observed_official_source'),
                           ['source_player_id', 'event_id', 'alias'])
                alias = clean(row['team_label'])
                upsert(connection, 'team_aliases', dict(team_id=tid, event_id=event, alias=alias,
                       alias_normalized=normalized(alias), source_id=source_id), ['team_id', 'event_id', 'alias'])
            all_zero = {(r['event_key'], r['metric_code']) for r in data['exports/metric_quality.csv'] if r['all_zero'] == 'True'}
            old_stats = {tuple(row[k] for k in ('event_id', 'scope_id', 'player_id', 'team_id', 'metric_id')): dict(row)
                         for row in connection.execute('SELECT * FROM player_stats')}
            old_by_source = {(r['event_id'], r['scope_id'], r['source_player_id'], r['team_id'], r['metric_id']): r for r in old_stats.values()}
            new_keys = set()
            new_source_keys = set()
            for row in data['exports/player_stats_long.csv']:
                event, uid, tid, metric = row['event_key'], row['source_player_id'], row['source_team_id'], row['metric_code']
                definition = metrics[metric]
                raw = row['raw_value'].strip()
                value = float(raw) * definition['multiplier'] if row['value_status'] == 'present' else None
                flags = []
                if (event, metric) in all_zero:
                    flags.append('source_all_zero_unverified')
                if row['recovered_from_related_response'] == 'True':
                    flags.append('recovered_related_response')
                if metric == 'avg_kd':
                    flags.append('pagination_cross_verified')
                if definition['normalized_unit'] == 'percent' and value is not None and value > 100:
                    flags.append('percentage_outside_expected_range')
                record = dict(event_id=event, scope_id=event + ':season:all_teams', player_id=identities[uid], source_player_id=uid,
                              team_id=tid, metric_id=metric, raw_value=raw or None, value=value,
                              display_value=row['display_value'], value_status=row['value_status'],
                              official_rank=integer(row['official_rank']), api_rank=integer(row['api_rank']),
                              calculated_rank_desc=integer(row['calculated_rank_desc']), source_id=source_ids[(event, metric)],
                              source_sort=row['source_sort'], recovered=int(row['recovered_from_related_response'] == 'True'),
                              collected_at=row['collected_at'], quality_flags=json.dumps(flags), is_active=1)
                keys = ['event_id', 'scope_id', 'player_id', 'team_id', 'metric_id']
                key = tuple(record[k] for k in keys)
                if key in new_keys:
                    raise ValueError(f'Identity merge creates conflicting statistics {key}')
                new_keys.add(key)
                source_key = (event, record['scope_id'], uid, tid, metric)
                new_source_keys.add(source_key)
                previous = old_by_source.get(source_key)
                if previous and previous != record:
                    connection.execute('INSERT INTO stat_revisions(run_id,event_id,source_player_id,metric_id,previous_record_json,changed_at) VALUES(?,?,?,?,?,?)',
                                       (run_id, event, uid, metric, json.dumps(previous, ensure_ascii=False), now))
                    if previous['player_id'] != record['player_id']:
                        connection.execute('UPDATE player_stats SET player_id=? WHERE event_id=? AND scope_id=? AND source_player_id=? AND team_id=? AND metric_id=?',
                                           (record['player_id'], *source_key))
                upsert(connection, 'player_stats', record, keys)
            for key, previous in old_stats.items():
                source_key = (previous['event_id'], previous['scope_id'], previous['source_player_id'], previous['team_id'], previous['metric_id'])
                if source_key not in new_source_keys and previous['is_active'] and events.get(previous['event_id'], {}).get('target_pel', '').lower() == 'true':
                    connection.execute('INSERT INTO stat_revisions(run_id,event_id,source_player_id,metric_id,previous_record_json,changed_at) VALUES(?,?,?,?,?,?)',
                                       (run_id, previous['event_id'], previous['source_player_id'], previous['metric_id'], json.dumps(previous, ensure_ascii=False), now))
                    connection.execute('UPDATE player_stats SET is_active=0 WHERE event_id=? AND scope_id=? AND player_id=? AND team_id=? AND metric_id=?', key)
            incoming_source_keys = set()
            for row in data['exports/player_stats_all_source_fields.csv']:
                event, uid = row['event_key'], row['source_player_id']
                incoming_source_keys.add((event, uid, row['source_team_id'], row['field']))
                upsert(connection, 'source_numeric_stats', dict(event_id=event, source_player_id=uid, player_id=identities[uid],
                       team_id=row['source_team_id'], field_id=row['field'], raw_value=row['raw_value'],
                       source_id=source_ids[(event, row['source_sort'])], source_sort=row['source_sort'],
                       collected_at=row['collected_at'], is_active=1), ['event_id', 'source_player_id', 'team_id', 'field_id'])
            for old in connection.execute('SELECT event_id,source_player_id,team_id,field_id FROM source_numeric_stats WHERE is_active=1').fetchall():
                if tuple(old) not in incoming_source_keys:
                    connection.execute('UPDATE source_numeric_stats SET is_active=0 WHERE event_id=? AND source_player_id=? AND team_id=? AND field_id=?', tuple(old))
            for old in connection.execute('SELECT event_id,source_player_id,team_id FROM rosters WHERE is_active=1').fetchall():
                if tuple(old) not in roster:
                    connection.execute('UPDATE rosters SET is_active=0 WHERE event_id=? AND source_player_id=? AND team_id=?', tuple(old))
            for event, metric in all_zero:
                upsert(connection, 'quality_findings', dict(finding_key=f'all_zero/{event}/{metric}', kind='source_all_zero',
                       severity='review', event_id=event, metric_id=metric, detail='该赛季来源指标全部为零，独立口径尚待核验。',
                       resolution='Preserved source zeros and flagged all affected facts'), ['finding_key'])
            for (event, metric), task in coverage.items():
                if task['status'] != 'success':
                    upsert(connection, 'quality_findings', dict(finding_key=f'collection/{event}/{metric}', kind=task['status'],
                           severity='info', event_id=event, metric_id=metric, detail=task['verification_note'],
                           resolution='Source state and final verification retained'), ['finding_key'])
            for row in data['exports/quality_issues.csv']:
                event, metric = row['task_key'].split('/')
                upsert(connection, 'quality_findings', dict(finding_key=f'{row["task_key"]}/{row["issue"]}/{row["detail"]}',
                       kind=row['issue'], severity='info', event_id=event, metric_id=metric, detail=row['detail'],
                       resolution='Identical repeated page record removed from normalized import'), ['finding_key'])
            for row in data['exports/player_stats_all_source_fields.csv']:
                if float(row['raw_value']) < 0:
                    event, uid, field = row['event_key'], row['source_player_id'], row['field']
                    upsert(connection, 'quality_findings', dict(finding_key=f'negative/{event}/{uid}/{field}',
                           kind='negative_source_field', severity='review', event_id=event, metric_id=None,
                           detail=f'{uid} / {field} / {row["raw_value"]}', resolution='Preserved raw value; field semantics need confirmation'), ['finding_key'])
            fk_errors = connection.execute('PRAGMA foreign_key_check').fetchall()
            if fk_errors:
                raise ValueError(f'Foreign-key validation failed {len(fk_errors)}')
            actual = connection.execute('SELECT count(*) FROM player_stats WHERE is_active=1').fetchone()[0]
            if actual != len(data['exports/player_stats_long.csv']):
                raise ValueError('Imported fact count mismatch')
            summary = dict(status='imported', run_id=run_id, fingerprint=fingerprint, main_stats=actual,
                           source_numeric_stats=len(data['exports/player_stats_all_source_fields.csv']), source_player_ids=len(identities),
                           canonical_players=len(set(identities.values())), roster_rows=len(roster))
            connection.execute('UPDATE import_runs SET completed_at=?,summary_json=? WHERE run_id=?', (now, json.dumps(summary), run_id))
            connection.commit()
            return summary
        except Exception:
            connection.rollback()
            raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    print(json.dumps(import_data(args.db), ensure_ascii=False, indent=2))
