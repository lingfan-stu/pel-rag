#!/usr/bin/env bash
# Run only on the chosen Ubuntu 24.04 server, after cloning code and uploading data.
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then echo 'Run using sudo.' >&2; exit 1; fi
if [ ! -f /opt/pel-rag/app.py ]; then echo 'Clone the private repository to /opt/pel-rag first.' >&2; exit 1; fi
if [ ! -f /etc/pel-rag.env ]; then echo 'Install the generated .env.server as /etc/pel-rag.env first.' >&2; exit 1; fi
. /etc/os-release
if [ "$ID" != ubuntu ] || [ "$VERSION_ID" != 24.04 ]; then echo 'This installer targets Ubuntu 24.04. Adapt and review for other systems.' >&2; exit 1; fi
apt-get update
apt-get install -y python3.12 python3.12-venv git nginx
id pel >/dev/null 2>&1 || useradd --system --home-dir /opt/pel-rag --shell /usr/sbin/nologin pel
cd /opt/pel-rag
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
install -d -o pel -g pel -m 700 storage chroma_db exports
chown -R pel:pel storage chroma_db exports
chown root:pel /etc/pel-rag.env
chmod 640 /etc/pel-rag.env
install -m 644 deploy/pel-rag.service /etc/systemd/system/pel-rag.service
systemctl daemon-reload
echo 'Dependencies and service unit installed. Restore data before starting the service.'
echo 'After restore, run: sudo chown -R pel:pel /opt/pel-rag/storage /opt/pel-rag/chroma_db /opt/pel-rag/exports'
echo 'Then run: sudo systemctl enable --now pel-rag'
