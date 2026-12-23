# PEL 职业选手数据库与可视化平台

阶段六已完成阿里云 ECS 公网发布，当前入口为 `http://8.136.218.176`（HTTP + 共享访问密码，仅适合课程演示；访问密码明文传输，HTTPS 证书待后续启用）。已完成安全组放行 80、Nginx 反向代理、systemd 常驻服务、真实百炼问答、SQLite 问答日志、重启持久化与私有备份验收，详见 [阶段六验收报告](阶段六_部署准备与验收报告.md)。部署验收脚本为 `validate_deploy.py`，本地结果位于 `exports/stage6/validation.json`。

远程 Git 已完成，代码按项目所有者授权公开托管于 [lingfan-stu/pel-rag](https://github.com/lingfan-stu/pel-rag)。`main` 已推送，ECS 代码位于 `/opt/pel-rag`。服务器上的 56,910 条统计、23 个检索片段和模型缓存检查通过。密钥、数据库和模型不在仓库中。

首次使用 Git 和 ECS，可按 [Git 托管与服务器部署操作清单](deploy/Git托管与服务器部署操作清单.md) 操作，清单针对已购买的 Alibaba Cloud Linux 3，并区分 Windows 本机命令与服务器命令。一键 HTTP 发布脚本为 `deploy/publish_ip_http.sh`；HTTPS 升级步骤见 [公网 IP、HTTPS 与网站密码登录](deploy/IP公网HTTPS部署.md)。

问答已升级为百炼语义理解与工具选择，支持口语表达、连续追问、赛季趋势与单指标最高值分析，并增加对比雷达图。实现与限制见 [语义理解升级说明](问答系统语义理解升级说明.md)。新增离线检查使用 `& '.\.venv\Scripts\python.exe' validate_conversation.py`，真实模型检查追加 `--live`，会产生 API 用量。

阶段五已接入百炼 `qwen4-35b-a3b`，支持 SQL 精确查询、ChromaDB 文字检索、混合回答、来源引用和会话记录。[打开本地智能问答](http://127.0.0.1:8501/chat)，验收结果见 [问答流程验收报告](阶段五_问答流程验收报告.md)。

文字资料包含 20 篇官方来源事实摘要及 3 篇项目口径说明，保存在 `data/`。覆盖详情、30 道标准题及缺口见 [RAG 文字资料采集报告](阶段五_RAG文字资料采集报告.md)。本批涉及 12 个赛季，其中 7 个赛季有总决赛赛果证据。公众号文章暂未取得可核验直链。

本地使用 BGE 中文模型生成向量，API 配置见 `.env.example`，实际凭据保存在被 Git 忽略的 `.env` 中。新环境第一次建立索引时执行 `& '.\.venv\Scripts\python.exe' ingest.py --download-model`；模型已缓存后执行 `& '.\.venv\Scripts\python.exe' ingest.py` 即可更新资料。问答复核命令为 `& '.\.venv\Scripts\python.exe' validate_qa.py`，该命令使用本地模式，不产生云端模型调用。

阶段四已完成，可通过本地 Streamlit 页面查询排行榜、查看选手档案、比较选手和分析跨赛季趋势。当前数据库覆盖 17 个赛季、381 个官方选手 ID、30 项指标。

在本目录中执行以下 PowerShell 命令启动，浏览器打开 <http://127.0.0.1:8501>：

```powershell
& '.\.venv\Scripts\python.exe' -m streamlit run app.py
```

也可运行 `启动可视化.ps1`。停止服务使用运行窗口中的 `Ctrl+C`；需要其他端口时执行 `& '.\启动可视化.ps1' -Port 8502`。服务只监听本机地址。

新环境建议使用 Python 3.12，先安装依赖：

```powershell
python -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements.txt
```

页面包括数据总览、赛事排行榜、选手档案、选手对比、跨赛季趋势、数据质量与来源。排行榜支持年份、赛事、战队、指标、升降序和 Top N；对比支持 2–4 名选手与多个赛季，各结果表提供 CSV 下载。

阶段四功能与验收记录见 [查询、对比与可视化验收报告](阶段四_查询对比与可视化验收报告.md)。复核命令为 `& '.\.venv\Scripts\python.exe' validate_app.py`，结果写入 `exports/stage4/validation_summary.json`。

出场数缺少独立核验来源，对应筛选暂不可用；同名但官方 ID 不同的选手保留独立身份。场均指标和比率按赛季展示，不直接相加或平均生成生涯数值。

阶段三数据库与清洗已完成。数据库位于 `storage/pel.db`，详见 [阶段三验收报告](阶段三_数据库与清洗验收报告.md)。

- `schema.sql` 和 `import_stats.py` 提供建表、校验及事务导入。
- `config/metric_dictionary.csv` 记录指标单位、换算和跨季聚合规则。
- `exports/stage3/player_identity_review.csv` 列出 8 组同名不同 ID 的待核验身份。
- `queries.py` 支持按官方 ID 或历史昵称查询，例如 `python queries.py Paraboy --metric general_kill_num`。
- `validate_database.py` 验证外键、去重、单位换算、重复导入、来源快照和失败回滚。

已完成官网当前目录内 2020–2026 年 17 个正式 PEL 联赛赛季的 30 项指标采集与核验。

- 381 个官方选手 ID，1,897 个选手赛季记录。
- 56,910 条标准化指标记录，覆盖 510 个赛季指标组合。
- 同时导出响应中全部 74 个数值字段，共 140,378 条。

详细范围、异常、恢复依据和验收结果见 [采集验收报告](阶段一二_采集验收报告.md)。

优先使用 `exports/player_season_wide.csv` 查看选手赛季数据，使用 `exports/player_stats_long.csv` 导入关系型数据库。2019 年未出现在官方目录中，5 个全零组合及 18 个需交叉核验或补全的组合已在报告中说明。

复现处理流程如下，需先具备保存的原始采集快照。

```bash
python collector/process_collection.py raw/pel_history_raw.json
python collector/audit_collection.py
python collector/finalize_report.py
```
