# Git 托管与服务器部署操作清单

本清单针对目前已购买的 Alibaba Cloud Linux 3、2 核 4 GiB 实例。已通过 Workbench 登录，在 `/opt/pel-rag` 克隆公开仓库、安装 Python 3.11 与项目依赖并恢复数据，SQL 和文字检索检查通过；秘密配置、systemd 常驻服务、安全组 TCP 80 与 Nginx HTTP 公网入口均已完成验收，当前入口为 `http://8.136.218.176`。以下私有仓库示例供其他项目参考。

当前项目已按所有者明确授权推送到公开仓库 `https://github.com/lingfan-stu/pel-rag.git`。本机 `origin` 和 `main` 跟踪关系已配置，下面的仓库创建及 `remote add` 步骤无需重复。实际 ECS 可直接克隆公开仓库，无需私有仓库部署密钥。以下私有仓库步骤保留供其他项目参考。

## 三个位置各自负责什么

| 位置 | 作用 |
|---|---|
| Windows 本机 `D:\Codexworksapce\小组作业\pel-rag` | 开发、测试、Git 提交、生成数据包 |
| 已授权的 GitHub 公开仓库 | 保存代码版本，供团队协作及服务器获取 |
| 阿里云 ECS | 常驻运行 Python 网站、SQLite、ChromaDB 和本地小型向量模型 |

Qwen 对话模型由百炼 API 提供。ECS 上运行的是应用和数据服务，百炼 API Key 由独立服务器配置提供。

## 1. 创建并推送私有仓库

登录 GitHub，点击 New repository，仓库名填写 `pel-rag`，选择 Private。因为本地已经有完整 Git 历史，新仓库保持空白，不勾选 README、.gitignore 或 License。复制新仓库页面的 HTTPS 地址。

在 Windows PowerShell 执行以下命令，将示例用户名替换为实际账户。

```powershell
Set-Location -LiteralPath 'D:\Codexworksapce\小组作业\pel-rag'
git remote add origin https://github.com/YOUR_USERNAME/pel-rag.git
git push -u origin main
```

上述 add 仅用于首次关联远程。本项目已完成关联，后续使用 `git push`。推送如弹出浏览器登录，使用自己的 GitHub 账号完成认证。如终端要求令牌，仅在本机认证界面输入，不写到命令、URL 或聊天中。首次快照作者是 Codex，后续团队提交可设置本仓库的真实作者信息。

推送后刷新仓库，应看到 app.py、deploy、data 等文件。`.env`、`.env.server`、storage、raw、dist 和运行日志均被排除，数据库通过独立数据包传输。

官方说明见 [将本地 Git 项目推送至新仓库](https://docs.github.com/en/get-started/using-git/about-git)。

## 2. 登录已购买的服务器

ECS 控制台点击“远程连接”，选择 Workbench。现有实例可先选择私网地址登录。登录信息由阿里云页面输入，私钥和密码不发到聊天中。

进入终端后先执行只读检查。

```bash
cat /etc/os-release
uname -m
whoami
free -h
df -h /
```

终端已确认系统为 Alibaba Cloud Linux 3.2104 U14.2。脚本支持 root 或通过 sudo 安装，不更改系统默认 Python；旧版 SQLite 的兼容处理仅作用于项目虚拟环境。

目前未配置公网访问入口。Workbench 私网登录可用于管理；Git 拉取、依赖下载和百炼端点的出网连接已实际验证。出网可用不代表外部浏览器可以访问网站。

若采用直接公网访问方案，可在实例详情的“分配公网 IP”或“全部操作 → 更改带宽”进入配置页，将带宽设置为大于零。先核对计费方式与费用，再由本人确认开通。没有自动开通公网带宽或购买 EIP。

参考 [Workbench 连接说明](https://help.aliyun.com/zh/ecs/user-guide/workbench-overview/) 和 [公网 IP 分配与费用说明](https://help.aliyun.com/zh/ecs/user-guide/public-ip-address)。

## 3. 首次部署可先上传现有发布包

私有 Git 服务器拉取还需要配置仓库认证。首次部署可先使用由本地 Git 提交生成的代码压缩包，完成部署后再设置服务器只读拉取，避免将首次验证与仓库认证混在一起。

在 Workbench 文件管理中，将以下五个文件逐个上传到当前登录用户的家目录。可用 `echo "$HOME"` 查看上传目标。

```text
dist/pel-code-stage6.tar.gz
dist/pel-code-stage6.tar.gz.sha256
dist/pel-data-stage6.zip
dist/pel-data-stage6.zip.sha256
.env.server
```

前四个文件在项目 dist 文件夹，最后一个在项目根目录。服务器配置含真实密钥与访问密码，使用私有文件上传，不公开分享。Workbench 的上传操作见 [文件管理说明](https://help.aliyun.com/zh/ecs/user-guide/use-workbench-to-upload-a-file-to-a-linux-instance)。

以下命令仅适用于首次部署、`/opt/pel-rag` 尚不存在的情况。若目录已有项目，先检查内容，避免覆盖。

```bash
cd "$HOME"
sha256sum -c pel-code-stage6.tar.gz.sha256
sha256sum -c pel-data-stage6.zip.sha256
test ! -e /opt/pel-rag
```

先确认上述检查成功，再继续执行。

```bash
sudo mkdir /opt/pel-rag
sudo tar -xzf "$HOME/pel-code-stage6.tar.gz" -C /opt/pel-rag
sudo install -m 600 "$HOME/.env.server" /etc/pel-rag.env
cd /opt/pel-rag
sudo bash deploy/bootstrap_alinux3.sh
```

安装脚本为本系统安装 Python 3.11、Git 和 Nginx，建立独立虚拟环境，安装固定依赖，并检查 SQLite 版本和 Chroma 导入。上述依赖、SQLite 兼容处理及数据恢复已在真实 ECS 验证；脚本配置生产用户和常驻服务的步骤仍待执行。

安装成功后恢复数据和启动服务。

```bash
cd /opt/pel-rag
sudo .venv/bin/python deploy/data_bundle.py restore "$HOME/pel-data-stage6.zip" --target /opt/pel-rag
sudo chown -R pel:pel storage chroma_db exports
sudo systemctl enable --now pel-rag
sudo systemctl status pel-rag --no-pager
curl --fail http://127.0.0.1:8501/_stcore/health
```

恢复脚本拒绝覆盖已有数据库或非空向量库。健康接口返回 ok 仅说明服务运行，还需登录并测试问答。

## 4. 验证网站和持久化

当前服务绑定服务器本机 127.0.0.1，因此仅开放 8501 安全组不会使它对外可访问。先通过 SSH 隧道验证，之后再选择 HTTPS 代理或按课程演示需要配置受限来源的临时访问入口。

有公网 SSH 地址后，在 Windows PowerShell 中执行，用户名和公网 IP 替换为实际值。

```powershell
ssh -N -L 8502:127.0.0.1:8501 USER@PUBLIC_IP
```

保持终端打开，浏览器访问 `http://127.0.0.1:8502/chat`。访问密码在本机 `.env.server` 的 PEL_ACCESS_PASSWORD 中查看，不是 ECS 登录密码。

验证排行榜、选手对比、口语问答和规则检索。随后在 ECS 终端重启应用服务。

```bash
sudo systemctl restart pel-rag
sudo journalctl -u pel-rag -n 50 --no-pager
```

检查服务恢复、数据保留和会话日志可恢复。上述命令重启应用进程，不重启整台 ECS。

正式共享使用 Nginx HTTPS 反向代理。Alibaba Cloud Linux 3 的站点文件位于 `/etc/nginx/conf.d/pel-rag.conf`，模板为 deploy/nginx.conf.example，须替换域名和证书路径并通过 nginx -t 后启用。没有域名证书时，先完成隧道验收，再根据实际演示范围确定公网入口。

## 5. 从 Git 获取更新

本实例已经克隆公开仓库，`/opt/pel-rag` 包含 `.git`，可以使用 `git -C /opt/pel-rag pull --ff-only` 获取更新。更新前备份数据，并按变更检查依赖、执行验证、重启服务。无需为公开仓库配置部署密钥。

以下仅适用于未来改用私有仓库或代码压缩包部署的情况：

GitHub 可为该仓库配置只读 Deploy key，服务器保管私钥，GitHub 仓库 Settings → Deploy keys 只填写公钥，不勾选写入权限。生成新密钥前检查路径，不能覆盖已有密钥。然后使用仓库的 SSH 地址克隆至全新目录。

通过发布包安装的 /opt/pel-rag 默认不包含 .git。不能直接在该目录执行 git pull。需要将远程仓库克隆到新的代码目录，核对版本后迁移现有忽略目录并切换服务，或先在新的发布目录生成下一版代码包。具体切换时先做私有备份，避免覆盖运行中的数据库。

部署密钥说明见 [GitHub 官方文档](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys)。本项目公开托管和服务器依赖、数据安装已经完成，生产配置与公网访问仍待完成。
