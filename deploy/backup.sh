#!/usr/bin/env bash
# Private backup preserves chat history. Keep this archive outside the Git repository.
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then echo 'Run using sudo.' >&2; exit 1; fi
cd /opt/pel-rag
install -d -o root -g root -m 700 /var/backups/pel-rag
backup_path="/var/backups/pel-rag/pel-$(date -u +%Y%m%dT%H%M%SZ).zip"
umask 077
.venv/bin/python deploy/data_bundle.py --env-file /etc/pel-rag.env create "$backup_path" --include-chat-history
.venv/bin/python deploy/data_bundle.py verify "$backup_path"
