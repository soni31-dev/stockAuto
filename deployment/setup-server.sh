#!/bin/bash
# =============================================================================
# Stock Automation - Complete Server Setup Script for Hetzner
# Run this as root on a fresh Ubuntu 24.04 server
# Usage: bash setup-server.sh
# =============================================================================

set -euo pipefail

echo "============================================="
echo " Stock Automation - Server Setup"
echo " $(date)"
echo "============================================="
echo ""

# ----------------------------
# VARIABLES - CHANGE THESE
# ----------------------------
APP_USER="trading"
APP_DIR="/opt/stock_automation"
DB_NAME="stock_automation"
DB_USER="trading_user"
DB_PASSWORD="$(openssl rand -base64 24)"  # auto-generated
FERNET_KEY=""  # will be generated
JWT_SECRET=""  # will be generated
ADMIN_PASSWORD="${ADMIN_PASSWORD:-$(openssl rand -base64 18)}"  # pass ADMIN_PASSWORD=... or a random one is generated
GITHUB_REPO="https://github.com/soni31-dev/stockAuto.git"
DOMAIN=""  # set this if you have a domain, leave empty for IP-only

echo "[INFO] DB password will be: $DB_PASSWORD"
echo "[INFO] Save this password somewhere safe!"
echo ""

# ----------------------------
# 1. System Update
# ----------------------------
echo "[1/10] Updating system packages..."
apt update && apt upgrade -y
apt install -y \
    curl wget git build-essential \
    python3.12 python3.12-venv python3.12-dev python3-pip \
    postgresql postgresql-contrib \
    nginx certbot python3-certbot-nginx \
    ufw fail2ban \
    supervisor

echo "  Done."

# ----------------------------
# 2. Create app user
# ----------------------------
echo "[2/10] Creating application user..."
if id "$APP_USER" &>/dev/null; then
    echo "  User $APP_USER already exists."
else
    useradd -m -s /bin/bash "$APP_USER"
    echo "  User $APP_USER created."
fi

# ----------------------------
# 3. PostgreSQL Setup
# ----------------------------
echo "[3/10] Setting up PostgreSQL..."
systemctl enable postgresql
systemctl start postgresql

sudo -u postgres psql -tc "SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'" | grep -q 1 || \
    sudo -u postgres psql -c "CREATE USER $DB_USER WITH PASSWORD '$DB_PASSWORD';"

sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1 || \
    sudo -u postgres psql -c "CREATE DATABASE $DB_NAME OWNER $DB_USER;"

sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE $DB_NAME TO $DB_USER;"
sudo -u postgres psql -d "$DB_NAME" -c "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
sudo -u postgres psql -d "$DB_NAME" -c "GRANT ALL ON SCHEMA public TO $DB_USER;"
sudo -u postgres psql -d "$DB_NAME" -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO $DB_USER;"
sudo -u postgres psql -d "$DB_NAME" -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO $DB_USER;"

# Allow password auth for local connections
PG_HBA=$(sudo -u postgres psql -t -c "SHOW hba_file;" | xargs)
if ! grep -q "$DB_USER" "$PG_HBA"; then
    sed -i "/^# IPv4 local connections/a host    $DB_NAME    $DB_USER    127.0.0.1/32    md5" "$PG_HBA"
    systemctl reload postgresql
fi

echo "  PostgreSQL ready. DB=$DB_NAME, User=$DB_USER"

# ----------------------------
# 4. Clone Repository
# ----------------------------
echo "[4/10] Cloning repository..."
mkdir -p "$APP_DIR"
if [ -d "$APP_DIR/.git" ]; then
    cd "$APP_DIR" && git pull origin main
else
    git clone "$GITHUB_REPO" "$APP_DIR"
fi
chown -R "$APP_USER:$APP_USER" "$APP_DIR"
echo "  Code deployed to $APP_DIR"

# ----------------------------
# 5. Python Virtual Environment
# ----------------------------
echo "[5/10] Setting up Python environment..."
cd "$APP_DIR"
sudo -u "$APP_USER" python3.12 -m venv venv
sudo -u "$APP_USER" bash -c "source $APP_DIR/venv/bin/activate && pip install --upgrade pip && pip install -r requirements.txt"
echo "  Python dependencies installed."

# ----------------------------
# 6. Generate Secrets & Create .env
# ----------------------------
echo "[6/10] Generating secrets and creating config..."
FERNET_KEY=$(sudo -u "$APP_USER" bash -c "source $APP_DIR/venv/bin/activate && python3 -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\"")
JWT_SECRET=$(openssl rand -hex 32)
ADMIN_HASH=$(sudo -u "$APP_USER" bash -c "source $APP_DIR/venv/bin/activate && python3 -c \"from passlib.context import CryptContext; print(CryptContext(schemes=['bcrypt']).hash('$ADMIN_PASSWORD'))\"")

mkdir -p "$APP_DIR/config"
cat > "$APP_DIR/config/.env" << ENVEOF
DB_HOST=localhost
DB_PORT=5432
DB_NAME=$DB_NAME
DB_USER=$DB_USER
DB_PASSWORD=$DB_PASSWORD
ENVIRONMENT=development
FERNET_KEY=$FERNET_KEY
JWT_SECRET_KEY=$JWT_SECRET
JWT_ALGORITHM=HS256
JWT_EXPIRATION_HOURS=24
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH=$ADMIN_HASH
FYERS_APP_ID=
FYERS_SECRET_KEY=
FYERS_REDIRECT_URL=https://trade.fyers.in/api-login/redirect-uri/login/v3
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
DISCORD_WEBHOOK_URL=
ENVEOF

chown "$APP_USER:$APP_USER" "$APP_DIR/config/.env"
chmod 600 "$APP_DIR/config/.env"
echo "  Config created at $APP_DIR/config/.env"

# ----------------------------
# 7. Database Migrations & Seeds
# ----------------------------
echo "[7/10] Running database migrations and seeds..."
cd "$APP_DIR"

# Base schemas
for f in database/schemas/init_db.sql database/schemas/system_config.sql \
         database/schemas/credentials.sql database/schemas/accounts.sql \
         database/schemas/account_config.sql database/schemas/positions.sql \
         database/schemas/event_calendar.sql database/schemas/market_regime_log.sql \
         database/schemas/stock_selection_log.sql database/schemas/orb_ranges.sql \
         database/schemas/daily_watchlist.sql database/schemas/fii_dii_data.sql \
         database/schemas/fii_dii_bias_log.sql; do
    if [ -f "$f" ]; then
        PGPASSWORD="$DB_PASSWORD" psql -h localhost -U "$DB_USER" -d "$DB_NAME" -f "$f" 2>/dev/null || true
    fi
done

# Migrations (in order)
for f in $(ls database/schemas/migrations/*.sql 2>/dev/null | sort); do
    PGPASSWORD="$DB_PASSWORD" psql -h localhost -U "$DB_USER" -d "$DB_NAME" -f "$f" 2>/dev/null || true
done

# Seeds
for f in $(ls database/seeds/*.sql 2>/dev/null | sort); do
    PGPASSWORD="$DB_PASSWORD" psql -h localhost -U "$DB_USER" -d "$DB_NAME" -f "$f" 2>/dev/null || true
done

TABLE_COUNT=$(PGPASSWORD="$DB_PASSWORD" psql -h localhost -U "$DB_USER" -d "$DB_NAME" -t -c "SELECT count(*) FROM pg_tables WHERE schemaname='public';")
CONFIG_COUNT=$(PGPASSWORD="$DB_PASSWORD" psql -h localhost -U "$DB_USER" -d "$DB_NAME" -t -c "SELECT count(*) FROM system_config;" 2>/dev/null || echo "0")
echo "  Database ready: $TABLE_COUNT tables, $CONFIG_COUNT config params"

# ----------------------------
# 8. Frontend Build
# ----------------------------
echo "[8/10] Building frontend..."
if command -v node &>/dev/null; then
    echo "  Node.js already installed."
else
    curl -fsSL https://deb.nodesource.com/setup_20.x | bash -
    apt install -y nodejs
fi

cd "$APP_DIR/frontend"
sudo -u "$APP_USER" npm install
sudo -u "$APP_USER" npm run build
echo "  Frontend built."

# ----------------------------
# 9. Nginx + Systemd Setup
# ----------------------------
echo "[9/10] Configuring Nginx and systemd..."

# Systemd service
cat > /etc/systemd/system/stock-automation.service << 'SVCEOF'
[Unit]
Description=Stock Automation Trading System
After=network.target postgresql.service
Requires=postgresql.service

[Service]
Type=simple
User=trading
Group=trading
WorkingDirectory=/opt/stock_automation
Environment=PATH=/opt/stock_automation/venv/bin:/usr/local/bin:/usr/bin
ExecStart=/opt/stock_automation/venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --workers 2
Restart=always
RestartSec=5
StartLimitBurst=5
StartLimitIntervalSec=60

StandardOutput=journal
StandardError=journal
SyslogIdentifier=stock-automation

[Install]
WantedBy=multi-user.target
SVCEOF

systemctl daemon-reload
systemctl enable stock-automation

# Nginx config
SERVER_NAME="${DOMAIN:-_}"
cat > /etc/nginx/sites-available/stock-automation << NGXEOF
server {
    listen 80;
    server_name $SERVER_NAME;

    # Frontend (static files from Vite build)
    location / {
        root $APP_DIR/frontend/dist;
        try_files \$uri \$uri/ /index.html;
    }

    # Backend API
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }

    # WebSocket
    location /ws {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
    }

    # Health check
    location /health {
        proxy_pass http://127.0.0.1:8000;
    }
}
NGXEOF

ln -sf /etc/nginx/sites-available/stock-automation /etc/nginx/sites-enabled/
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl restart nginx
systemctl enable nginx

echo "  Nginx and systemd configured."

# ----------------------------
# 10. Firewall & Security
# ----------------------------
echo "[10/10] Configuring firewall..."
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp    # SSH
ufw allow 80/tcp    # HTTP
ufw allow 443/tcp   # HTTPS
ufw --force enable

# fail2ban
cat > /etc/fail2ban/jail.local << 'F2BEOF'
[DEFAULT]
bantime = 3600
findtime = 600
maxretry = 5

[sshd]
enabled = true
port = ssh
maxretry = 5
bantime = 3600
F2BEOF
systemctl enable fail2ban
systemctl restart fail2ban

echo "  Firewall enabled: ports 22, 80, 443"

# ----------------------------
# START THE APP
# ----------------------------
echo ""
echo "Starting the application..."
systemctl start stock-automation
sleep 3

if curl -sf http://localhost:8000/health > /dev/null 2>&1; then
    HEALTH="HEALTHY"
else
    HEALTH="Backend may still be starting..."
fi

# ----------------------------
# SUMMARY
# ----------------------------
SERVER_IP=$(curl -s ifconfig.me 2>/dev/null || hostname -I | awk '{print $1}')

echo ""
echo "============================================="
echo " SETUP COMPLETE!"
echo "============================================="
echo ""
echo " Server IP:     $SERVER_IP"
echo " Dashboard:     http://$SERVER_IP"
echo " API Docs:      http://$SERVER_IP/api/docs"
echo " Backend:       $HEALTH"
echo ""
echo " Login:         admin / $ADMIN_PASSWORD"
echo ""
echo " DB Password:   $DB_PASSWORD"
echo " Fernet Key:    $FERNET_KEY"
echo " JWT Secret:    $JWT_SECRET"
echo ""
echo " SAVE THESE CREDENTIALS SOMEWHERE SAFE!"
echo ""
echo " Config file:   $APP_DIR/config/.env"
echo " Logs:          journalctl -u stock-automation -f"
echo " Restart:       systemctl restart stock-automation"
echo ""
echo " Next steps:"
echo "  1. Add FYERS API keys to $APP_DIR/config/.env"
echo "  2. (Optional) Set up SSL: certbot --nginx -d yourdomain.com"
echo "  3. (Optional) Add Telegram bot token for alerts"
echo "============================================="
