---
doc_id: "project_method_001"
title: "总量指标的跨赛季使用口径"
source_url: null
published_at: null
source_kind: "project_methodology"
publisher: "PEL数据库项目"
source_path: "config/metric_dictionary.csv"
event_id: null
event_ids: []
doc_types: ["methodology"]
stage: "项目统计口径"
player_ids: []
team_ids: []
metric_ids: ["general_kill_num"]
collected_at: "2026-12-22T04:44:38.959456+00:00"
content_form: "project_methodology"
review_status: "source_checked"
reviewer: "Codex"
human_reviewed: false
verification_method: "local_metric_dictionary"
version: 1
supersedes: null
---

# 总量指标的跨赛季使用口径

## 已核对事实

本项目保留每季官方公布的总量值。跨季求和前需核对赛事、统计阶段和参赛范围，避免将重叠统计重复相加。

字典条目 general_kill_num 的单位为 count，聚合规则为 sum_disjoint_compatible_scopes。

## 出处定位

config/metric_dictionary.csv 中的 general_kill_num；出场数缺失另见阶段三验收报告。

项目来源文件为 `config/metric_dictionary.csv`。

## 适用范围

本条说明描述项目的统计处理口径。
