"""Validate the deliverables and write the phase-one/two handover report."""
import csv
import json
import sys
from collections import Counter, defaultdict

from process_collection import ROOT


def read_csv(name):
    with (ROOT / name).open(encoding='utf-8-sig') as handle:
        return list(csv.DictReader(handle))


def main():
    stats = read_csv('exports/player_stats_long.csv')
    coverage = read_csv('exports/coverage.csv')
    quality = read_csv('exports/metric_quality.csv')
    audit = json.loads((ROOT / 'exports/audit_summary.json').read_text(encoding='utf-8'))
    summary = json.loads((ROOT / 'exports/summary.json').read_text(encoding='utf-8'))
    key = lambda r: (r['event_key'], r['source_player_id'], r['metric_code'])
    assert len(stats) == len({key(r) for r in stats}) == 56910
    assert len(coverage) == 510 and all(r['status'].startswith('success') for r in coverage)
    assert audit['ui_sample_checks'] == audit['ui_samples_passed'] == 30
    assert audit['source_field_conflicts'] == 0 and audit['seasons_same_population'] == 17
    assert sum(r['recovered_from_related_response'] == 'True' for r in stats) == 71
    assert all(not r['official_rank'] for r in stats if r['recovered_from_related_response'] == 'True')
    seasons = defaultdict(set)
    names = {}
    for row in stats:
        seasons[row['event_key']].add(row['source_player_id'])
        names[row['event_key']] = row['event_label']
    zero = [r for r in quality if r['all_zero'] == 'True']
    status_counts = Counter(r['status'] for r in coverage)
    lines = [
        '# PEL 阶段一、阶段二数据采集与验收报告', '',
        '已完成当前官方目录覆盖范围内的正式 PEL 联赛历史采集、标准化导出和质量核验。', '',
        '## 数据范围与交付规模', '',
        '| 项目 | 数量 |', '|---|---:|',
        '| 官方赛事目录条目 | 48 |', '| 正式 PEL 联赛赛季 | 17 |',
        '| 年份范围 | 2020–2026 |', '| 官网筛选指标 | 30 |',
        '| 赛季×指标任务 | 510 |', '| 官方选手 ID | 381 |',
        '| 选手×赛季记录 | 1,897 |', '| 标准化指标记录 | 56,910 |',
        '| 原始响应中数值字段 | 74 |', '| 全数值字段去重记录 | 140,378 |', '',
        '381 是官方来源选手 ID 数量。跨 ID 改名、重名、战队实体合并属于后续数据库阶段的身份核验工作。', '',
        '官网赛事目录未包含 2019 年联赛，因此本交付范围起于 2020 年。杯赛、资格赛、邀请赛、国际赛和测试赛保留在目录中并标记范围，正式联赛统计仅包含目标 17 个赛季。', '',
        '## 各赛季覆盖', '', '| 赛事 | 官方选手 ID 数 | 指标数 | 标准化记录数 |', '|---|---:|---:|---:|'
    ]
    for event_id in sorted(seasons):
        count = len(seasons[event_id])
        lines.append(f'| {names[event_id]} | {count} | 30 | {count * 30:,} |')
    lines += [
        '', '## 采集方法与溯源', '',
        '使用用户已登录的夸克浏览器，通过官方网站现有 IDE 客户端调用正常赛事查询接口。采集过程使用串行请求，间隔至少 2.3 秒，按赛事、指标和分页记录原始响应，支持失败记录和重新导出。', '',
        '官方入口为 https://gp.qq.com/act/a20210207match_data/player_rank.html ，业务接口为 https://comm.ams.game.qq.com/ide/ 。采集保存赛事统计、官方选手与战队 ID、查询参数和时间，不保存登录凭据。', '',
        '完整运行快照保存于 `raw/pel_history_raw.json`，每个任务的响应及恢复依据位于 `raw/tasks/`。原始 JSON 保留接口返回精度和附加字段，CSV 同时提供原始值、标准单位、页面显示值与来源字段。', '',
        '主要字段包括 `event_key`、`source_player_id`、`source_team_id`、`metric_code`、`raw_value`、`normalized_value`、`display_value`、`official_rank`、`calculated_rank_desc`、`source_sort`、`collected_at` 和 `raw_file`。', '',
        '## 完整性和异常处理', '',
        f'- {status_counts["success"]} 个组合依据正常分页结果直接取得。',
        f'- {status_counts["success_verified_cross_metric"]} 个 KD 组合的 `next` 标记持续返回 1，后续页为空。将其完整选手 ID 集合及每个 KD 数值与已到末页的场均淘汰响应逐项对照，全部一致，标记为 `success_verified_cross_metric`。',
        '- 2023 春季赛总淘汰响应取得 40 名选手，而其他 29 项指标均覆盖 111 名。其余 71 名的总淘汰字段由该赛季完整的场均淘汰原始响应恢复，标记为 `success_recovered_related_response`。恢复记录的 `source_sort=avg_kill_num`，保留 `recovered_from_related_response=True`，官方名次留空，提供独立的计算降序排名。',
        '- 2026 夏季赛击倒数后续分页有 40 条重复选手记录，数值与先前响应完全一致。原始记录保留，标准化导出去重，处理记录位于 `quality_issues.csv`。',
        '- 17 个赛季分别核对了全部 30 项指标的选手集合，均一致。全量数值字段跨响应核对未发现冲突。',
        '- 30 条样本与此前已读取的官方页面展示逐项对照，全部一致，详见 `ui_sample_validation.csv`。样本覆盖 2026 夏季赛击倒榜前 20 名及 2026 春季赛北京 JDG 两项指标共 10 条。', '',
        '## 全零指标提醒', '',
        '以下来源字段在对应赛季全为零。保留官方原值并单独标记。全零可能涉及历史统计口径或数据填充值，后续分析应显示提示并核对来源，避免据此断言选手完全没有相关表现。', '',
        '| 赛事 | 指标 |', '|---|---|'
    ]
    metric_labels = {r['metric_code']: r['metric_label'] for r in coverage}
    for row in zero:
        lines.append(f'| {names[row["event_key"]]} | {metric_labels[row["metric_code"]]} |')
    lines += [
        '', '## 阶段一附加来源调查', '',
        '已保存官方选手详情、俱乐部及赛程页，并读取选手详情页公开脚本 `PlayerDetails.js`。选手详情页显示的“总场次”由 `Math.round(general_kill_num / avg_kill_num)` 推算，平均淘汰为零时设为零。这不是独立取得的精确出场分母，存在精度及零淘汰选手局限。后续如使用推算场次须明确标注，跨赛季加权统计仍需核对独立分母。', '',
        '排行榜响应还包含总伤害、总存活时间、总移动距离及其他最大值、最小值等附加数值字段。74 个实际数值字段及各自覆盖条数见 `config/source_fields.csv`，全量原始数值见 `player_stats_all_source_fields.csv`。附加字段保留来源单位，30 项展示指标另有标准化单位，避免混用。', '',
        '## 交付文件与使用方式', '',
        '| 文件 | 用途 |', '|---|---|',
        '| `exports/player_season_wide.csv` | 1,897 行选手赛季宽表，适合 Excel 和可视化 |',
        '| `exports/player_stats_long.csv` | 56,910 行标准化指标长表，适合 SQLite 导入 |',
        '| `exports/player_stats_all_source_fields.csv` | 140,378 行全部 74 个数值来源字段 |',
        '| `exports/player_event_roster.csv` | 选手赛季及当时所属战队清单 |',
        '| `exports/by_event/` | 按赛季拆分的标准化指标 CSV |',
        '| `exports/coverage.csv`、`coverage_matrix.csv` | 510 个组合的覆盖状态与异常说明 |',
        '| `exports/metric_quality.csv`、`population_validation.csv` | 缺失、全零和选手集合检查 |',
        '| `config/events.csv`、`metrics.csv`、`teams.csv` | 官方目录及字段映射 |',
        '| `raw/pel_history_raw.json`、`raw/tasks/` | 原始响应和逐项溯源 |',
        '| `collector/` | 目录生成、浏览器采集、处理、核验及报告脚本 |', '',
        'CSV 使用 UTF-8 BOM 编码，可直接用 Excel 打开。字段为零与空缺分别保留，恢复数据的名次空缺具有明确原因。未来阶段可以在此基础上设计 SQLite、选手身份映射、统计服务、可视化和 RAG 问答。', '',
        '最后一次额外在线复核请求出现登录过期，未产生额外的有效标准分页响应。现有交付的 KD 完整性以已经保存的原始响应、空页记录及独立排序响应的逐项交叉核对为依据，原始运行中的失败状态与最终核验状态分别保留。'
    ]
    report = '\n'.join(lines) + '\n'
    (ROOT / '阶段一二_采集验收报告.md').write_text(report, encoding='utf-8')
    (ROOT / 'source_inventory.md').write_text('# 数据源与覆盖说明\n\n完整记录见 [阶段一二采集验收报告](阶段一二_采集验收报告.md)。\n\n' + '\n'.join(lines[lines.index('## 采集方法与溯源'):]) + '\n', encoding='utf-8')
    (ROOT / 'README.md').write_text(
        '# PEL 历史赛事数据采集成果\n\n'
        '已完成官网当前目录内 2020–2026 年 17 个正式 PEL 联赛赛季的 30 项指标采集与核验。\n\n'
        '- 381 个官方选手 ID，1,897 个选手赛季记录。\n'
        '- 56,910 条标准化指标记录，覆盖 510 个赛季指标组合。\n'
        '- 同时导出响应中全部 74 个数值字段，共 140,378 条。\n\n'
        '详细范围、异常、恢复依据和验收结果见 [采集验收报告](阶段一二_采集验收报告.md)。\n\n'
        '优先使用 `exports/player_season_wide.csv` 查看选手赛季数据，使用 `exports/player_stats_long.csv` 导入关系型数据库。'
        '2019 年未出现在官方目录中，5 个全零组合及 18 个需交叉核验或补全的组合已在报告中说明。\n\n'
        '复现处理流程如下，需先具备保存的原始采集快照。\n\n'
        '```bash\npython collector/process_collection.py raw/pel_history_raw.json\n'
        'python collector/audit_collection.py\npython collector/finalize_report.py\n```\n', encoding='utf-8')
    summary.update(audit)
    summary['recovered_records'] = 71
    summary['all_zero_combinations'] = len(zero)
    summary['final_validation'] = 'passed'
    (ROOT / 'exports/final_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
