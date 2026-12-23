#!/usr/bin/env bash
# Publish the PEL app over public HTTP on port 80 via Nginx, without a TLS certificate.
# Run on ECS as root after opening TCP 80 in the security group.
# Usage: bash deploy/publish_ip_http.sh [PUBLIC_IP] [--replace-nginx]
set -euo pipefail

PUBLIC_IP="${1:-8.136.218.176}"
REPLACE_NGINX=0
for arg in "$@"; do
  if [ "$arg" = "--replace-nginx" ]; then REPLACE_NGINX=1; fi
  case "$arg" in
    8.136.218.176|[0-9]*.[0-9]*.[0-9]*.[0-9]*) PUBLIC_IP="$arg" ;;
  esac
done

if [ "$(id -u)" -ne 0 ]; then echo 'Run using sudo.' >&2; exit 1; fi
if [ ! -f /opt/pel-rag/app.py ]; then echo 'Missing /opt/pel-rag/app.py' >&2; exit 1; fi
if [ ! -f /etc/pel-rag.env ]; then echo 'Missing /etc/pel-rag.env' >&2; exit 1; fi
if [ -d /opt/pel-rag/.git ]; then
  echo '[1/5] Updating code from Git...'
  git -C /opt/pel-rag pull --ff-only
else
  echo '[1/5] No .git directory; using existing code.'
fi

curl_local() { curl --noproxy '*' -fsS "$@"; }
echo '[2/5] Checking application service...'
if ! curl_local http://127.0.0.1:8501/_stcore/health >/dev/null; then
  systemctl enable --now pel-rag
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    curl_local http://127.0.0.1:8501/_stcore/health >/dev/null && break
    sleep 2
  done
fi
curl_local http://127.0.0.1:8501/_stcore/health >/dev/null

CONF=/etc/nginx/conf.d/pel-rag.conf
echo '[3/5] Installing Nginx HTTP proxy...'
if [ -e "$CONF" ]; then
  if grep -q 'PEL public IP HTTP demo proxy' "$CONF"; then
    echo 'Existing PEL HTTP config found, keeping it.'
  elif [ "$REPLACE_NGINX" -eq 1 ]; then
    cp -a "$CONF" /etc/nginx/pel-rag.pre-http.conf.bak
    echo "Backed up existing config to /etc/nginx/pel-rag.pre-http.conf.bak"
  else
    echo "Refusing to overwrite $CONF. Back it up and rerun with --replace-nginx." >&2
    exit 1
  fi
fi
if ! grep -q 'PEL public IP HTTP demo proxy' "$CONF" 2>/dev/null; then
  sed "s/PUBLIC_IP/$PUBLIC_IP/g" /opt/pel-rag/deploy/nginx-ip-http.conf.example > "$CONF"
fi

echo '[4/5] Validating and starting Nginx...'
nginx -t
systemctl enable --now nginx
systemctl reload nginx
curl_local -H "Host: $PUBLIC_IP" http://127.0.0.1/_stcore/health >/dev/null

echo '[5/5] Service status:'
systemctl is-active pel-rag nginx
systemctl is-enabled pel-rag nginx
echo "HTTP entry: http://$PUBLIC_IP (TCP 80 must be allowed in the ECS security group)"
echo 'WARNING: password is transmitted in cleartext over HTTP; switch to HTTPS for real use.'
