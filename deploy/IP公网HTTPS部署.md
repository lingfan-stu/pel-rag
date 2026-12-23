# 公网 IP、HTTPS 与网站密码登录

目标入口为 `https://8.136.218.176`。服务器应用继续监听 `127.0.0.1:8501`，Nginx 提供外部 HTTPS，Streamlit 保留原有共享密码登录。域名不是使用 IP 证书的前提。

当前状态（2026-12-23）：按“先不申请证书”的决定，已先行通过 `deploy/publish_ip_http.sh` 以 HTTP 发布 `http://8.136.218.176`，安全组已放行 TCP 80，Nginx 与应用服务均 active，公网浏览器登录与百炼问答验收通过；访问密码目前明文传输，仅适合课程演示。TCP 443 尚未放行、证书尚未申请，因此下面的 HTTPS 入口配置仍需按步骤执行，不能将 `https://8.136.218.176` 当作已上线地址。执行第 2 步时 `/etc/nginx/conf.d/pel-rag.conf` 已存在 HTTP 配置，需先备份再替换为证书验证配置。

## 1. 最后确认

公开入口会允许任何人访问密码登录页；登录后的访客可以查看项目数据并使用会消耗百炼额度的问答。密码仅通过 HTTPS 输入。API Key 不发送到浏览器。

执行前需确认公开 TCP 80、443 端口（IPv4 0.0.0.0/0），80 仅用于证书验证和 HTTPS 跳转，8501 不开放。证书申请会接受 Let's Encrypt 当时适用的订阅协议，并将公网 IP 写入公开证书透明度记录。不得未获确认自动执行 `--agree-tos`。

本次查到的协议为 https://letsencrypt.org/documents/LE-SA-v1.8-July-06-2026.pdf；执行时复核 ACME directory 的 `meta.termsOfService`，如协议变化重新确认。

## 2. 准备证书验证入口

以下是 ECS Linux 命令。在安全组获准放行上述两个 TCP 端口后执行。配置文件必须不存在；若已存在，先人工检查并备份，不覆盖其他站点。

```bash
cd /opt/pel-rag
git pull --ff-only
test ! -e /etc/nginx/conf.d/pel-rag.conf
install -d -m 755 /var/lib/pel-acme/.well-known/acme-challenge
sed 's/PUBLIC_IP/8.136.218.176/g' deploy/nginx-ip-acme.conf.example > /etc/nginx/conf.d/pel-rag.conf
nginx -t && systemctl enable --now nginx
python3.11 -m venv /opt/pel-certbot
/opt/pel-certbot/bin/python -m pip install 'certbot>=5.4,<6'
/opt/pel-certbot/bin/certbot --version
```

上述 `test` 失败时停止，后续命令不要继续。证书工具独立于应用虚拟环境。未获得证书前，80 端口除验证路径外返回 404，不提供密码登录。

## 3. 申请 IP 证书

仅在明确同意协议及证书申请后运行。使用无邮箱账户，不提供其他个人信息；证书失效提醒依靠定期运维检查。

```bash
/opt/pel-certbot/bin/certbot certonly --non-interactive --agree-tos --register-unsafely-without-email --webroot -w /var/lib/pel-acme --required-profile shortlived --ip-address 8.136.218.176 --cert-name 8.136.218.176
```

如申请失败，保留验证入口并排查 80 端口可达性和 CA 输出，不启用自签名证书或关闭证书验证。注意申请频率限制，不反复申请。

## 4. 启用 HTTPS 与自动续期

仅在 `/etc/letsencrypt/live/8.136.218.176/fullchain.pem` 和 `privkey.pem` 存在后执行。保留证书验证入口配置的备份。

```bash
cd /opt/pel-rag
cp -a /etc/nginx/conf.d/pel-rag.conf /etc/nginx/pel-rag.pre-https.conf.bak
sed 's/PUBLIC_IP/8.136.218.176/g' deploy/nginx-ip-https.conf.example > /etc/nginx/conf.d/pel-rag.conf
nginx -t && systemctl reload nginx
install -m 644 deploy/pel-certbot-renew.service /etc/systemd/system/
install -m 644 deploy/pel-certbot-renew.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now pel-certbot-renew.timer
systemctl list-timers pel-certbot-renew.timer --no-pager
```

`nginx -t` 失败时不要 reload，恢复上述备份并重新校验。IP 证书仅约六天有效，必须持续运行自动续期，监控失败日志与证书有效期。续期成功后 hook 校验并 reload Nginx。

## 5. 验收

在 ECS 执行以下检查，不使用 `-k` 跳过证书校验：

```bash
curl --fail https://8.136.218.176/_stcore/health
curl --head http://8.136.218.176/
systemctl is-enabled pel-rag nginx pel-certbot-renew.timer
systemctl is-active pel-rag nginx
```

然后在外部浏览器打开目标地址，确认有效 HTTPS、未登录显示密码页、错误密码被拒绝、正确密码可访问排行榜和问答、退出后不能继续访问数据。密码从本机 `.env.server` 获取，不记入代码、URL、公开仓库或部署日志。

出现 502 时检查 `pel-rag`；超时检查安全组与 Nginx 监听；证书问题检查续期服务日志。证书验证接口健康不能代替浏览器实际登录验收。

官方依据：[IP 证书与 Certbot](https://letsencrypt.org/2026/03/11/shorter-certs-certbot)、[证书配置 profile](https://letsencrypt.org/docs/profiles/)。
