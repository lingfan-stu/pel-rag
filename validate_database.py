"""Validate real imports, provenance, identity ambiguity and transactional rollback."""
import csv
from collections import Counter, defaultdict
import json
from pathlib import Path
from unittest.mock import patch

import import_stats
from database import ROOT, DEFAULT_DB, connect
from queries import find_players, player_history


def export_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if fields is None:
        fields = list(rows[0]) if rows else []
    with path.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def table_counts():
    with connect(readonly=True) as connection:
        tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {table: connection.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for table in tables}


def validate():
    out = ROOT / 'exports' / 'stage3'
    out.mkdir(parents=True, exist_ok=True)
    before = table_counts()
    repeated_import = import_stats.import_data()
    after = table_counts()
    assert repeated_import['status'] == 'unchanged' and before == after
    original_load, original_upsert = import_stats.load_inputs, import_stats.upsert

    def forced_load():
        values = list(original_load())
        values[-1] = 'rollback-probe-' + values[-1]
        return tuple(values)

    written = 0

    def fail_mid_import(connection, table, record, keys):
        nonlocal written
        original_upsert(connection, table, record, keys)
        if table == 'player_stats':
            written += 1
            if written == 1000:
                raise RuntimeError('Intentional transaction rollback verification')

    failed = False
    with patch.object(import_stats, 'load_inputs', forced_load), patch.object(import_stats, 'upsert', fail_mid_import):
        try:
            import_stats.import_data()
        except RuntimeError as error:
            assert str(error) == 'Intentional transaction rollback verification'
            failed = True
    assert failed and table_counts() == after
    with connect() as connection:
        connection.execute('BEGIN')
        base_count = connection.execute('SELECT count(*) FROM v_player_stats').fetchone()[0]
        alias = connection.execute('SELECT * FROM team_aliases LIMIT 1').fetchone()
        connection.execute('INSERT INTO team_aliases(team_id,event_id,alias,alias_normalized,source_id) VALUES(?,?,?,?,?)',
                           (alias['team_id'],alias['event_id'],'Historical alias verification','historical alias verification',alias['source_id']))
        assert connection.execute('SELECT count(*) FROM v_player_stats').fetchone()[0] == base_count
        connection.rollback()
    with connect(readonly=True) as connection:
        def query(sql, args=()):
            return [dict(row) for row in connection.execute(sql, args)]
        assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not connection.execute('PRAGMA foreign_key_check').fetchall()
        duplicates = connection.execute('''SELECT count(*) FROM (
            SELECT event_id,scope_id,player_id,team_id,metric_id,count(*) n
            FROM player_stats GROUP BY event_id,scope_id,player_id,team_id,metric_id HAVING n>1)''').fetchone()[0]
        assert duplicates == 0
        assert connection.execute('SELECT count(*) FROM v_player_stats').fetchone()[0] == 56910
        assert connection.execute('SELECT count(*) FROM source_numeric_stats WHERE is_active=1').fetchone()[0] == 140378
        assert connection.execute('SELECT count(*) FROM rosters WHERE appearances IS NOT NULL').fetchone()[0] == 0
        assert connection.execute('SELECT count(*) FROM player_stats WHERE recovered=1 AND official_rank IS NOT NULL').fetchone()[0] == 0
        snapshots = query('SELECT * FROM source_snapshots')
        for snapshot in snapshots:
            assert import_stats.digest(ROOT / snapshot['snapshot_path']) == snapshot['content_sha256']
        metric_dict = query('SELECT * FROM metrics ORDER BY metric_id')
        export_csv(ROOT / 'config/metric_dictionary.csv', metric_dict)
        roster = query('''SELECT r.*,s.raw_path,s.url FROM v_player_seasons r
                         JOIN sources s USING(source_id)
                         ORDER BY r.starts_at,r.source_player_id''')
        export_csv(out / 'player_alias_timeline.csv', roster)
        team_timeline = query('''SELECT a.team_id,a.event_id,e.name AS event_name,a.alias,a.alias_normalized,s.raw_path
                                FROM team_aliases a JOIN events e USING(event_id) JOIN sources s USING(source_id)
                                ORDER BY a.team_id,e.starts_at''')
        export_csv(out / 'team_alias_timeline.csv', team_timeline)
        by_alias, by_id = defaultdict(list), defaultdict(list)
        for row in roster:
            by_alias[import_stats.normalized(row['nickname'])].append(row)
            by_id[row['source_player_id']].append(row)
        review = []
        for alias, records in sorted(by_alias.items()):
            ids = sorted({r['source_player_id'] for r in records})
            if len(ids) > 1:
                review.append(dict(reason='same_normalized_nickname_multiple_source_ids', nickname=alias,
                                   source_player_ids=' | '.join(ids),
                                   observed_names=' | '.join(sorted({r['nickname'] for r in records})),
                                   events=' | '.join(sorted({r['event_id'] for r in records})),
                                   evidence_paths=' | '.join(sorted({r['raw_path'] for r in records})),
                                   status='pending_review_keep_separate'))
        export_csv(out / 'player_identity_review.csv', review,
                   ['reason', 'nickname', 'source_player_ids', 'observed_names', 'events', 'evidence_paths', 'status'])
        renamed = []
        for uid, records in sorted(by_id.items()):
            names = sorted({r['nickname'] for r in records})
            if len(names) > 1:
                renamed.append({'source_player_id': uid, 'observed_nicknames': ' | '.join(names),
                                'event_count': len({r['event_id'] for r in records}),
                                'status': 'linked_by_official_source_id',
                                'evidence_paths': ' | '.join(sorted({r['raw_path'] for r in records}))})
        export_csv(out / 'player_rename_summary.csv', renamed,
                   ['source_player_id', 'observed_nicknames', 'event_count', 'status', 'evidence_paths'])
        findings = query('SELECT * FROM quality_findings ORDER BY severity,kind,event_id,metric_id')
        export_csv(out / 'quality_findings.csv', findings)
        alias_sample = find_players('Paraboy')
        assert len(alias_sample) == 1
        history = player_history(alias_sample[0]['player_id'], 'general_kill_num')
        assert len(history) > 1 and len({r['historical_team_name'] for r in history}) > 1
        export_csv(out / 'example_Paraboy_history.csv', history)
        sample = import_stats.read_csv(ROOT / 'exports/ui_sample_validation.csv')
        sample_passed = 0
        for row in sample:
            result = connection.execute('''SELECT display_value FROM v_player_stats
                                          WHERE event_id=? AND metric_id=? AND registered_name=?''',
                                        (row['event_key'], row['metric_code'], import_stats.clean(row['player_label']))).fetchone()
            assert result and float(result['display_value']) == float(row['expected_display'])
            sample_passed += 1
        conversion_count = 0
        for row in query('''SELECT s.raw_value,s.value,m.multiplier FROM player_stats s JOIN metrics m USING(metric_id)
                           WHERE s.value_status='present' '''):
            assert abs(float(row['raw_value']) * row['multiplier'] - row['value']) < 1e-7
            conversion_count += 1
        summary = dict(database=str(DEFAULT_DB), integrity_check='ok', foreign_key_errors=0, duplicate_fact_keys=0,
                       main_stats=before['player_stats'], source_numeric_stats=before['source_numeric_stats'],
                       players=before['players'], source_player_identifiers=before['player_identifiers'], teams=before['teams'],
                       events=before['events'], rosters=before['rosters'], metrics=before['metrics'], tasks=before['collection_tasks'],
                       verified_source_snapshots=len(snapshots), sample_checks_passed=sample_passed,
                       numeric_conversions_checked=conversion_count, repeated_import='unchanged_all_table_counts',
                       rollback_test=f'passed_after_{written}_fact_writes', ambiguous_alias_groups=len(review),
                       team_alias_view_multiplicity_test='passed',
                       source_ids_with_renamed_nicknames=len(renamed),
                       quality_kinds=dict(Counter(r['kind'] for r in findings)),
                       unknown_appearance_rosters=before['rosters'],
                       example_history_seasons=len(history), final_status='passed')
    (out / 'validation_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    lines = ['# 阶段三数据库与数据清洗验收报告', '',
             '已将阶段一、二成果导入 SQLite，完成单位转换、历史身份记录、来源归档及一致性验证。', '',
             '| 交付项目 | 数量或结果 |', '|---|---:|',
             f'| 主指标事实 | {summary["main_stats"]:,} |', f'| 附加来源字段事实 | {summary["source_numeric_stats"]:,} |',
             f'| 官方选手身份 | {summary["players"]} |', f'| 选手赛季关系 | {summary["rosters"]:,} |',
             f'| 目标正式 PEL 赛季 | 17 |', f'| 全部来源赛事目录 | {summary["events"]} |',
             f'| 实际参赛战队来源 ID | {summary["teams"]} |', f'| 主指标 / 来源数值字段 | 30 / 74 |',
             '| 外键错误 / 重复事实键 | 0 / 0 |',
             f'| 归档原始来源快照 | {len(snapshots)} |', '| 页面样本对照 | 30 / 30 通过 |',
             '| 重复导入 | 全部表条数保持一致 |', '| 中途失败回滚 | 写入 1,000 条事实后模拟失败，全部表恢复 |', '',
             '## 身份与历史数据', '',
             '官方 `user_id` 作为跨赛季的来源身份关联键，昵称及注册名称按赛季存入别名表。当前未执行跨官方 ID 的人工身份合并。战队采用来源 `team_id`，历史队名按赛季保留。来源 ID 的连续性代表官方数据关联证据，独立的人员身份核验状态仍保留。', '',
             f'发现 {len(review)} 组规范化昵称关联多个来源 ID，详见 `exports/stage3/player_identity_review.csv`。这些身份分别保存，查询同名别名时返回候选列表。另有 {len(renamed)} 个来源 ID 在历史赛季出现多个昵称，完整时间线和证据路径均已导出。', '',
             '确认证据后的身份合并可通过 `config/player_identity_overrides.csv` 指定来源 ID、统一来源 ID、证据和 confirmed 决定。导入会验证 ID、证据、循环和同赛季冲突，失败时整批回滚。当前该文件仅含表头。', '',
             '## 清洗与质量标记', '',
             '注册名、昵称和队名经 Unicode NFKC、空白标准化，查询别名另采用大小写折叠。原始文本及数值仍可由来源快照追溯。时间统一为秒，已确认的距离指标统一为米，比例转换为百分比，KD 保留比值，原始值与页面显示值独立存储。', '',
             '5 个全零指标组合带有 `source_all_zero_unverified` 标记，17 个 KD 指标组合带有跨响应分页核验标记。2023 春季赛补齐的 71 条总淘汰记录带有恢复标记，官方排名保持空值，并保留独立计算排名。40 条已去除的完全相同分页重复记录保存在质量记录中。', '',
             f'附加字段负数记录共 {summary["quality_kinds"].get("negative_source_field", 0)} 条，保留原值并列为待核验来源异常。附加字段以来源单位保存，通过独立表和字典查询。', '',
             '所有赛季出场数保持 NULL，状态为 unknown。官网详情页使用总淘汰除以场均淘汰推算的场次缺少独立分母证明。指标字典为累计值、极值、场均和比率分别记录跨赛季聚合规则，场均和比率聚合需要对应分母。', '',
             '## 更新与事务', '',
             '输入 CSV、指标定义、身份决定、程序及原始任务 JSON 均参与导入指纹。相同输入重复执行直接返回 unchanged。来源快照按 SHA-256 归档并逐一复核；导入采用 SQLite 显式写事务，错误自动回滚。更正既有事实会保留 previous_record_json 及旧来源，完整数据更新中撤回的事实标记为非活动。问答日志表已建立。', '',
             '## 文件与使用', '',
             '- `storage/pel.db` 为已填充的 SQLite 数据库。',
             '- `schema.sql`、`database.py`、`import_stats.py` 为可复现建表与导入程序。',
             '- `config/metric_dictionary.csv` 包含单位、换算、聚合规则与分母要求。',
             '- `exports/stage3/` 包含身份审核、历史别名、质量报告及跨赛季查询样例。',
             '- `queries.py` 支持按官方 ID、当前或历史昵称查询跨赛季数据。', '',
             '在项目目录运行以下命令。', '', '```powershell',
             "& 'D:\\app\\python\\python.exe' import_stats.py",
             "& 'D:\\app\\python\\python.exe' queries.py Paraboy --metric general_kill_num",
             "& 'D:\\app\\python\\python.exe' validate_database.py", '```', '',
             '查询视图 `v_player_stats` 提供已清洗数值、历史战队、官方和计算排名、质量标记及来源路径；`v_player_seasons` 提供当季昵称、所属战队和出场数状态。', '',
             '本阶段使用现有官方采集成果，身份审核清单中的候选仍需补充独立证据，当前数据库保持其来源身份。']
    (ROOT / '阶段三_数据库与清洗验收报告.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    validate()
