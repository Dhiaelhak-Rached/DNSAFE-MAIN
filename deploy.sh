#!/usr/bin/env bash
# ============================================================================
#  DNSAFE — one-shot VPS deployment script (Ubuntu 22.04 / 24.04)
#
#  What this does:
#    1. Installs system packages (python3, nginx, certbot, git, docker, ufw)
#    2. Clones / updates the app repo into /opt/dnsafe
#    3. Builds a Python virtualenv and installs dependencies
#    4. Creates a systemd service running gunicorn on 127.0.0.1:8000
#    5. Configures nginx as an HTTPS reverse proxy for your domain
#    6. Requests a free Let's Encrypt SSL certificate (HTTP-01 challenge)
#    7. Opens firewall ports 22, 80, 443
#    8. Pulls the dnsReaper docker image used by the app
#
#  Run as root (or with sudo) on a fresh Ubuntu VPS:
#      sudo bash deploy.sh
#
#  REQUIREMENT before running: your domain's A record must point to this VPS.
#  See DEPLOY.md for Namecheap DNS steps.
# ============================================================================

set -euo pipefail

# ---------- CONFIG -----------------------------------------------------------
DOMAIN="dnsafe.io"
WWW_DOMAIN="www.dnsafe.io"
EMAIL_FOR_CERTBOT="racheddhiaelhakk@gmail.com"   # used for SSL renewal notices
REPO_URL="https://github.com/Dhiaelhak-Rached/DNSAFE-MAIN.git"
APP_DIR="/opt/dnsafe"
APP_USER="dnsafe"
SERVICE_NAME="dnsafe"
GUNICORN_BIND="127.0.0.1:8000"
GUNICORN_WORKERS=3
PYTHON_BIN="python3"
# A long random secret (replaces the hardcoded one in website/__init__.py).
# It is stored only in /etc/dnsafe.env (mode 0600), not in git.
FLASK_SECRET_KEY="$(openssl rand -hex 32 2>/dev/null || head -c 48 /dev/urandom | base64)"
# ----------------------------------------------------------------------------

log() { printf "\n\033[1;32m[deploy]\033[0m %s\n" "$*"; }
err() { printf "\n\033[1;31m[deploy:ERROR]\033[0m %s\n" "$*" >&2; }

if [[ $EUID -ne 0 ]]; then
    err "Run this script as root:  sudo bash deploy.sh"
    exit 1
fi

# ---------- 1. System packages ----------------------------------------------
log "Updating apt and installing base packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get upgrade -y
apt-get install -y \
    python3 python3-venv python3-pip \
    git curl ufw \
    nginx \
    certbot python3-certbot-nginx \
    ca-certificates gnupg lsb-release

# ---------- 2. Docker (needed by dnsreaper.py) ------------------------------
if ! command -v docker >/dev/null 2>&1; then
    log "Installing Docker"
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
        | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
    chmod a+r /etc/apt/keyrings/docker.gpg
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] \
https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
        > /etc/apt/sources.list.d/docker.list
    apt-get update -y
    apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin
    systemctl enable --now docker
else
    log "Docker already installed — skipping"
fi

# ---------- 2b. Subfinder (used by views.py for subdomain enumeration) ------
if ! command -v subfinder >/dev/null 2>&1; then
    log "Installing subfinder (ProjectDiscovery)"
    apt-get install -y unzip
    SF_VER="$(curl -fsSL https://api.github.com/repos/projectdiscovery/subfinder/releases/latest \
        | grep -oP '"tag_name":\s*"\K[^"]+')"
    SF_TMP="$(mktemp -d)"
    curl -fsSL -o "${SF_TMP}/subfinder.zip" \
        "https://github.com/projectdiscovery/subfinder/releases/download/${SF_VER}/subfinder_${SF_VER#v}_linux_amd64.zip"
    unzip -o "${SF_TMP}/subfinder.zip" -d "${SF_TMP}"
    install -m 0755 "${SF_TMP}/subfinder" /usr/local/bin/subfinder
    rm -rf "${SF_TMP}"
    subfinder -version || true
else
    log "subfinder already installed — skipping"
fi

# ---------- 3. App user ------------------------------------------------------
if ! id "$APP_USER" >/dev/null 2>&1; then
    log "Creating system user '$APP_USER'"
    useradd --system --create-home --shell /usr/sbin/nologin "$APP_USER"
fi
# Allow the app user to run docker (needed for dnsReaper subprocess)
usermod -aG docker "$APP_USER"

# ---------- 4. Clone / update repo ------------------------------------------
if [[ -d "$APP_DIR/.git" ]]; then
    log "Repo already cloned — pulling latest"
    git -C "$APP_DIR" pull --ff-only
else
    log "Cloning $REPO_URL into $APP_DIR"
    git clone "$REPO_URL" "$APP_DIR"
fi
chown -R "$APP_USER:$APP_USER" "$APP_DIR"

# ---------- 5. Python virtualenv + deps -------------------------------------
log "Building virtualenv and installing Python deps"
sudo -u "$APP_USER" "$PYTHON_BIN" -m venv "$APP_DIR/.venv"
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install --upgrade pip wheel
if [[ -f "$APP_DIR/requirements.txt" ]]; then
    sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"
else
    err "requirements.txt missing in repo — installing minimal set"
    sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install \
        Flask Flask-SQLAlchemy Flask-Login gunicorn
fi

# Make sure the instance/ folder (SQLite db lives here) is writable
mkdir -p "$APP_DIR/instance"
chown -R "$APP_USER:$APP_USER" "$APP_DIR/instance"

# ---------- 6. Environment file (secrets) -----------------------------------
log "Writing /etc/dnsafe.env (Flask secret key)"
cat >/etc/dnsafe.env <<EOF
FLASK_SECRET_KEY=${FLASK_SECRET_KEY}
EOF
chmod 600 /etc/dnsafe.env
chown root:"$APP_USER" /etc/dnsafe.env
chmod 640 /etc/dnsafe.env

# ---------- 7. systemd service ----------------------------------------------
log "Creating systemd unit /etc/systemd/system/${SERVICE_NAME}.service"
cat >/etc/systemd/system/${SERVICE_NAME}.service <<EOF
[Unit]
Description=DNSAFE Flask app (gunicorn)
After=network.target docker.service
Requires=docker.service

[Service]
Type=simple
User=${APP_USER}
Group=${APP_USER}
WorkingDirectory=${APP_DIR}
EnvironmentFile=/etc/dnsafe.env
ExecStart=${APP_DIR}/.venv/bin/gunicorn \\
    --workers ${GUNICORN_WORKERS} \\
    --bind ${GUNICORN_BIND} \\
    --timeout 600 \\
    --graceful-timeout 30 \\
    --access-logfile - \\
    --error-logfile - \\
    wsgi:app
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "$SERVICE_NAME"
systemctl restart "$SERVICE_NAME"

# ---------- 8. nginx (HTTP first, certbot upgrades to HTTPS) ----------------
log "Configuring nginx for ${DOMAIN}"
cat >/etc/nginx/sites-available/${SERVICE_NAME} <<EOF
server {
    listen 80;
    listen [::]:80;
    server_name ${DOMAIN} ${WWW_DOMAIN};

    client_max_body_size 10M;

    location / {
        proxy_pass         http://${GUNICORN_BIND};
        proxy_set_header   Host              \$host;
        proxy_set_header   X-Real-IP         \$remote_addr;
        proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto \$scheme;
        proxy_read_timeout 600s;
        proxy_send_timeout 600s;
        proxy_connect_timeout 60s;
    }
}
EOF
ln -sf /etc/nginx/sites-available/${SERVICE_NAME} /etc/nginx/sites-enabled/${SERVICE_NAME}
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx

# ---------- 9. Firewall ------------------------------------------------------
log "Configuring UFW firewall"
ufw allow OpenSSH || true
ufw allow 'Nginx Full' || true
yes | ufw enable || true

# ---------- 10. Pull dnsReaper docker image (one-time, speeds up first scan)
log "Pre-pulling dnsReaper docker image"
docker pull punksecurity/dnsreaper:2.0.3 || true

# ---------- 11. HTTPS via Let's Encrypt -------------------------------------
log "Requesting SSL certificate for ${DOMAIN} and ${WWW_DOMAIN}"
if certbot --nginx \
        -d "${DOMAIN}" -d "${WWW_DOMAIN}" \
        --non-interactive --agree-tos -m "${EMAIL_FOR_CERTBOT}" \
        --redirect; then
    log "HTTPS configured."
else
    err "Certbot failed. Most common cause: your domain's A record does not yet"
    err "point to this VPS. Fix DNS, then re-run:"
    err "    sudo certbot --nginx -d ${DOMAIN} -d ${WWW_DOMAIN} --redirect"
fi

# ---------- 12. Patch hardcoded SECRET_KEY (one-time, safe re-run) ----------
INIT_FILE="${APP_DIR}/website/__init__.py"
if grep -q "hjshjhdjah kjshkjdhjs" "$INIT_FILE"; then
    log "Replacing hardcoded SECRET_KEY in website/__init__.py with env var"
    sudo -u "$APP_USER" sed -i \
        "s|app.config\['SECRET_KEY'\] = 'hjshjhdjah kjshkjdhjs'|import os as _os; app.config['SECRET_KEY'] = _os.environ.get('FLASK_SECRET_KEY', 'change-me')|" \
        "$INIT_FILE"
    systemctl restart "$SERVICE_NAME"
fi

# ---------- Done -------------------------------------------------------------
log "Deployment complete."
echo
echo "    Site:        https://${DOMAIN}"
echo "    Service:     systemctl status ${SERVICE_NAME}"
echo "    App logs:    journalctl -u ${SERVICE_NAME} -f"
echo "    Nginx logs:  tail -f /var/log/nginx/{access,error}.log"
echo "    Update app:  cd ${APP_DIR} && sudo git pull && sudo systemctl restart ${SERVICE_NAME}"
echo
