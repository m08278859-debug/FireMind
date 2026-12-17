#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="/opt/firemind"
MODEL_URL="https://huggingface.co/Fire100/Fire_1/resolve/main/qwen2.5-coder-0.5b-instruct-q4_k_m%20(1).gguf"

log() { printf '[FireMind setup] %s\n' "$*"; }
fail() { log "ERROR: $*"; exit 1; }

[[ "$(id -u)" -eq 0 ]] || fail "Run this script as root."
[[ -d "$APP_DIR" ]] || fail "Repository directory not found: $APP_DIR"

log "Installing Docker and system tools..."
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io docker-compose-v2 nginx jq curl openssl python3-venv ufw
systemctl enable --now docker

log "Preparing HTTPS certificate renewal tool..."
python3 -m venv /opt/firemind-certbot
/opt/firemind-certbot/bin/pip install --upgrade pip certbot
CERTBOT="/opt/firemind-certbot/bin/certbot"
"$CERTBOT" --version

PUBLIC_IP="$(curl -fsS -H 'Authorization: Bearer Oracle' http://169.254.169.254/opc/v2/vnics/ | jq -r '.[0].publicIp // empty')"
[[ "$PUBLIC_IP" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || fail "Could not read the Oracle public IPv4 address."

log "Preparing HTTP challenge directory..."
mkdir -p /var/www/certbot/.well-known/acme-challenge
cat >/etc/nginx/sites-available/firemind-bootstrap <<'NGINX'
server {
    listen 80 default_server;
    server_name _;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }
    location / {
        return 404;
    }
}
NGINX
rm -f /etc/nginx/sites-enabled/default
ln -sfn /etc/nginx/sites-available/firemind-bootstrap /etc/nginx/sites-enabled/firemind
nginx -t
systemctl enable --now nginx

log "Requesting short-lived trusted HTTPS certificate for $PUBLIC_IP..."
"$CERTBOT" certonly --non-interactive --agree-tos --register-unsafely-without-email \
    --preferred-profile shortlived --webroot -w /var/www/certbot --ip-address "$PUBLIC_IP"

CERT_DIR="/etc/letsencrypt/live/$PUBLIC_IP"
[[ -s "$CERT_DIR/fullchain.pem" && -s "$CERT_DIR/privkey.pem" ]] || fail "Let's Encrypt certificate files were not created."

log "Configuring HTTPS reverse proxy..."
cat >/etc/nginx/conf.d/firemind-rate-limit.conf <<'NGINX'
limit_req_zone $binary_remote_addr zone=firemind_api:10m rate=2r/s;
NGINX

cat >/etc/nginx/sites-available/firemind <<NGINX
server {
    listen 80;
    server_name $PUBLIC_IP;
    location ^~ /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }
    location / {
        return 301 https://\$host\$request_uri;
    }
}

server {
    listen 443 ssl;
    server_name $PUBLIC_IP;

    ssl_certificate $CERT_DIR/fullchain.pem;
    ssl_certificate_key $CERT_DIR/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    add_header X-Content-Type-Options nosniff always;
    add_header Referrer-Policy no-referrer always;

    access_log off;
    client_max_body_size 1m;
    location / {
        limit_req zone=firemind_api burst=6 nodelay;
        limit_req_status 429;
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_read_timeout 200s;
    }
}
NGINX
ln -sfn /etc/nginx/sites-available/firemind /etc/nginx/sites-enabled/firemind
rm -f /etc/nginx/sites-enabled/firemind-bootstrap
nginx -t
systemctl reload nginx

log "Configuring certificate auto-renewal..."
cat >/etc/systemd/system/firemind-certbot-renew.service <<'UNIT'
[Unit]
Description=Renew FireMind public IP TLS certificate

[Service]
Type=oneshot
ExecStart=/opt/firemind-certbot/bin/certbot renew --quiet --deploy-hook "systemctl reload nginx"
UNIT

cat >/etc/systemd/system/firemind-certbot-renew.timer <<'UNIT'
[Unit]
Description=Check FireMind TLS certificate renewal hourly

[Timer]
OnCalendar=hourly
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now firemind-certbot-renew.timer

log "Generating a private API key..."
API_KEY="$(openssl rand -hex 32)"
cat >"$APP_DIR/.env" <<ENV
FIREMIND_API_KEY=$API_KEY
FIREMIND_ALLOWED_ORIGINS=
FIREMIND_ENV=production
MODEL_URL=$MODEL_URL
ENV
chmod 600 "$APP_DIR/.env"

log "Opening host firewall for SSH, HTTP and HTTPS..."
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable

log "Starting FireMind model downloader, llama.cpp and API gateway..."
cd "$APP_DIR"
docker compose up -d --build

cat >/root/firemind-connection.txt <<INFO
FireMind HTTPS endpoint: https://$PUBLIC_IP
API key: $API_KEY

Enter the HTTPS endpoint and API key in FireMind app Settings.
Keep this file private. Do not paste the API key into chats or public repositories.
Model startup may take several minutes while the GGUF file downloads and llama.cpp loads it.
Check status with: cd /opt/firemind && docker compose ps
Check logs with: cd /opt/firemind && docker compose logs --tail=100
INFO
chmod 600 /root/firemind-connection.txt

log "Bootstrap completed. Private connection details are in /root/firemind-connection.txt."
log "Check that the OCI VCN security rules allow inbound TCP ports 80 and 443."
