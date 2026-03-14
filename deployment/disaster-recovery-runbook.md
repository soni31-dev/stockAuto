# Disaster Recovery Runbook

## Story 16.4: Deployment Automation with Runbooks

---

## 1. Database Backup & Restore

### Backup (Daily automated via cron)
```bash
pg_dump -U trading_user -d stock_automation -Fc > /backups/db/stock_automation_$(date +%Y%m%d).dump
```

### Restore
```bash
# Stop service first
sudo systemctl stop stock-automation

# Restore from backup
pg_restore -U trading_user -d stock_automation -c /backups/db/stock_automation_YYYYMMDD.dump

# Restart service
sudo systemctl start stock-automation
```

## 2. VPS Rebuild from Scratch

### Prerequisites
- Fresh Ubuntu 22.04 VPS
- SSH key access
- GitHub repo access

### Steps
```bash
# 1. System setup
sudo apt update && sudo apt upgrade -y
sudo apt install -y python3.11 python3.11-venv postgresql nginx certbot

# 2. Create trading user
sudo useradd -m -s /bin/bash trading
sudo mkdir -p /opt/stock_automation

# 3. Clone repository
cd /opt/stock_automation
git clone https://github.com/your-repo/stock_Automation.git .

# 4. Python environment
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 5. Database setup
sudo -u postgres createdb stock_automation
sudo -u postgres createuser trading_user
for f in database/schemas/migrations/*.sql; do
    psql -U trading_user -d stock_automation -f "$f"
done

# 6. Environment configuration
cp config/.env.example config/.env
# Edit config/.env with production values

# 7. Security hardening
sudo bash deployment/harden-server.sh

# 8. Install and start service
sudo cp deployment/stock-automation.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable stock-automation
sudo systemctl start stock-automation

# 9. Restore database backup
pg_restore -U trading_user -d stock_automation /path/to/latest/backup.dump

# 10. Verify
curl http://localhost:8000/health
```

## 3. Credential Recovery

### FYERS API Credentials
1. Log into FYERS developer portal
2. Regenerate API keys
3. Update `config/.env` with new credentials
4. Restart service

### Database Password
```bash
sudo -u postgres psql -c "ALTER USER trading_user PASSWORD 'new_password';"
# Update config/.env
sudo systemctl restart stock-automation
```

### JWT Secret
```bash
# Generate new secret
python -c "import secrets; print(secrets.token_hex(32))"
# Update JWT_SECRET_KEY in config/.env
# Note: All active sessions will be invalidated
sudo systemctl restart stock-automation
```

## 4. API Reconnection

### FYERS WebSocket Disconnection
- System auto-reconnects via WebSocket managers (Story 1.4)
- If persistent: check FYERS API status page
- Verify API credentials haven't expired

### Database Connection Pool Exhaustion
```bash
# Check connections
psql -U trading_user -c "SELECT count(*) FROM pg_stat_activity WHERE datname='stock_automation';"
# Restart to clear pool
sudo systemctl restart stock-automation
```

## 5. Emergency Procedures

### Kill All Trading
1. Dashboard kill switch (fastest)
2. Telegram: Send /kill command
3. SSH: `sudo systemctl stop stock-automation`

### Market Hours Outage
- Priority: restore within 2 minutes
- Use `sudo systemctl restart stock-automation`
- If restart fails: run rollback.sh

## 6. Quarterly Restore Testing

- Schedule: First Saturday of each quarter
- Test: Full database restore to staging
- Verify: All API endpoints respond, WebSocket connects
- Document: Results in /backups/restore-test-log.txt
