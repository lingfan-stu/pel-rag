# 数据源与覆盖说明

完整记录见 [阶段一二采集验收报告](阶段一二_采集验收报告.md)。

## 采集方法与溯源

使用用户已登录的夸克浏览器，通过官方网站现有 IDE 客户端调用正常赛事查询接口。采集过程使用串行请求，间隔至少 2.3 秒，按赛事、指标和分页记录原始响应，支持失败记录和重新导出。

官方入口为 https://gp.qq.com/act/a20210207match_data/player_rank.html ，业务接口为 https://comm.ams.game.qq.com/ide/ 。采集保存赛事统计、官方选手与战队 ID、查询参数和时间，不保存登录凭据。

完整运行快照保存于 `raw/pel_history_raw.json`，每个任务的响应及恢复依据位于 `raw/tasks/`。原始 JSON 保留接口返回精度和附加字段，CSV 同时提供原始值、标准单位、页面显示值与来源字段。

主要字段包括 `event_key`、`source_player_id`、`source_team_id`、`metric_code`、`raw_value`、`normalized_value`、`display_value`、`official_rank`、`calculated_rank_desc`、`source_sort`、`collected_at` 和 `raw_file`。

## 完整性和异常处理

- 492 个组合依据正常分页结果直接取得。
- 17 个 KD 组合的 `next` 标记持续返回 1，后续页为空。将其完整选手 ID 集合及每个 KD 数值与已到末页的场均淘汰响应逐项对照，全部一致，标记为 `success_verified_cross_metric`。
- 2023 春季赛总淘汰响应取得 40 名选手，而其他 29 项指标均覆盖 111 名。其余 71 名的总淘汰字段由该赛季完整的场均淘汰原始响应恢复，标记为 `success_recovered_related_response`。恢复记录的 `source_sort=avg_kill_num`，保留 `recovered_from_related_response=True`，官方名次留空，提供独立的计算降序排名。
- 2026 夏季赛击倒数后续分页有 40 条重复选手记录，数值与先前响应完全一致。原始记录保留，标准化导出去重，处理记录位于 `quality_issues.csv`。
- 17 个赛季分别核对了全部 30 项指标的选手集合，均一致。全量数值字段跨响应核对未发现冲突。
- 30 条样本与此前已读取的官方页面展示逐项对照，全部一致，详见 `ui_sample_validation.csv`。样本覆盖 2026 夏季赛击倒榜前 20 名及 2026 春季赛北京 JDG 两项指标共 10 条。

## 全零指标提醒

以下来源字段在对应赛季全为零。保留官方原值并单独标记。全零可能涉及历史统计口径或数据填充值，后续分析应显示提示并核对来源，避免据此断言选手完全没有相关表现。

| 赛事 | 指标 |
|---|---|
| 2020PELS1 | 场均前期淘汰 |
| 2020PELS1 | 前期淘汰数 |
| 2020PELS3 | 场均前期淘汰 |
| 2023 PEL 春季赛 | 命中率 |
| 2023 PEL 夏季赛 | 命中率 |

## 阶段一附加来源调查

已保存官方选手详情、俱乐部及赛程页，并读取选手详情页公开脚本 `PlayerDetails.js`。选手详情页显示的“总场次”由 `Math.round(general_kill_num / avg_kill_num)` 推算，平均淘汰为零时设为零。这不是独立取得的精确出场分母，存在精度及零淘汰选手局限。后续如使用推算场次须明确标注，跨赛季加权统计仍需核对独立分母。

排行榜响应还包含总伤害、总存活时间、总移动距离及其他最大值、最小值等附加数值字段。74 个实际数值字段及各自覆盖条数见 `config/source_fields.csv`，全量原始数值见 `player_stats_all_source_fields.csv`。附加字段保留来源单位，30 项展示指标另有标准化单位，避免混用。

## 交付文件与使用方式

| 文件 | 用途 |
|---|---|
| `exports/player_season_wide.csv` | 1,897 行选手赛季宽表，适合 Excel 和可视化 |
| `exports/player_stats_long.csv` | 56,910 行标准化指标长表，适合 SQLite 导入 |
| `exports/player_stats_all_source_fields.csv` | 140,378 行全部 74 个数值来源字段 |
| `exports/player_event_roster.csv` | 选手赛季及当时所属战队清单 |
| `exports/by_event/` | 按赛季拆分的标准化指标 CSV |
| `exports/coverage.csv`、`coverage_matrix.csv` | 510 个组合的覆盖状态与异常说明 |
| `exports/metric_quality.csv`、`population_validation.csv` | 缺失、全零和选手集合检查 |
| `config/events.csv`、`metrics.csv`、`teams.csv` | 官方目录及字段映射 |
| `raw/pel_history_raw.json`、`raw/tasks/` | 原始响应和逐项溯源 |
| `collector/` | 目录生成、浏览器采集、处理、核验及报告脚本 |

CSV 使用 UTF-8 BOM 编码，可直接用 Excel 打开。字段为零与空缺分别保留，恢复数据的名次空缺具有明确原因。未来阶段可以在此基础上设计 SQLite、选手身份映射、统计服务、可视化和 RAG 问答。

最后一次额外在线复核请求出现登录过期，未产生额外的有效标准分页响应。现有交付的 KD 完整性以已经保存的原始响应、空页记录及独立排序响应的逐项交叉核对为依据，原始运行中的失败状态与最终核验状态分别保留。
