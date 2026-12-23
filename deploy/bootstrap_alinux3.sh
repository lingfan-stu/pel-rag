#!/usr/bin/env bash
# Alibaba Cloud Linux 3 standard image. Keep the system Python unchanged.
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then echo 'Run using sudo.' >&2; exit 1; fi
. /etc/os-release
if [ "$ID" != alinux ] || [[ "$VERSION_ID" != 3* ]]; then echo 'This installer targets Alibaba Cloud Linux 3.' >&2; exit 1; fi
if [ ! -f /opt/pel-rag/app.py ]; then echo 'Upload or clone code to /opt/pel-rag first.' >&2; exit 1; fi
if [ ! -f /etc/pel-rag.env ]; then echo 'Install .env.server as /etc/pel-rag.env first.' >&2; exit 1; fi
dnf install -y python3.11 git nginx
cd /opt/pel-rag
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python deploy/enable_sqlite_compat.py
.venv/bin/python -c 'import sqlite3; print("SQLite",sqlite3.sqlite_version); import chromadb; print("Chroma import passed")'
id pel >/dev/null 2>&1 || useradd --system --home-dir /opt/pel-rag --shell /sbin/nologin pel
install -d -o pel -g pel -m 700 storage chroma_db exports
chown -R pel:pel storage chroma_db exports
chown root:pel /etc/pel-rag.env
chmod 640 /etc/pel-rag.env
install -m 644 deploy/pel-rag.service /etc/systemd/system/pel-rag.service
systemctl daemon-reload
echo 'Dependencies and service unit installed. Restore the data package before starting pel-rag.'
echo 'For HTTPS, place the reviewed Nginx server configuration in /etc/nginx/conf.d/pel-rag.conf.'
