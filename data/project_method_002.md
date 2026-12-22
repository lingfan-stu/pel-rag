---
doc_id: "project_method_002"
title: "场均指标与出场数缺失的处理"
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
metric_ids: ["avg_kill_num"]
collected_at: "2026-12-22T04:44:38.959456+00:00"
content_form: "project_methodology"
review_status: "source_checked"
reviewer: "Codex"
human_reviewed: false
verification_method: "local_metric_dictionary"
version: 1
supersedes: null
---

# 场均指标与出场数缺失的处理

## 已核对事实

本项目缺少独立核验的出场数，出场数保存为空。跨赛季场均比较按赛季展示；加权生涯场均须先取得可信出场数。由舍入场均反推场次不能作为已核验出场数。

字典条目 avg_kill_num 的单位为 count_per_match，聚合规则为 weighted_mean_requires_appearances。

## 出处定位

config/metric_dictionary.csv 中的 avg_kill_num；出场数缺失另见阶段三验收报告。

项目来源文件为 `config/metric_dictionary.csv`。

## 适用范围

本条说明描述项目的统计处理口径。
