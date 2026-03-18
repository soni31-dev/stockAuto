#!/bin/bash
# Deployment script for stock_Automation
# Story 16.4: Deployment Automation with Runbooks
#
# Usage: ./deployment/deploy.sh [VPS_HOST] [VPS_USER]
# Example: ./deployment/deploy.sh 192.168.1.100 trading

set -euo pipefail

VPS_HOST="${1:-localhost}"
VPS_USER="${2:-trading}"
APP_DIR="/opt/stock_automation"
SERVICE_NAME="stock-automation"

echo "=== Deploying stock_Automation ==="
echo "Host: $VPS_USER@$VPS_HOST"
echo "Date: $(date)"
echo ""

# Step 1: Save current version for rollback
echo "[1/6] Saving current version for rollback..."
ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR && git rev-parse HEAD > .rollback_version 2>/dev/null || echo 'no-previous'"

# Step 2: Pull latest code
echo "[2/6] Pulling latest code..."
ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR && git pull origin main"

# Step 3: Install/update dependencies
echo "[3/6] Installing dependencies..."
ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR && pip install -r requirements.txt --quiet"
ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR/frontend && npm install --silent && npm run build"

# Step 4: Run database migrations
echo "[4/6] Running database migrations..."
ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR && for f in database/schemas/migrations/*.sql; do echo \"Running \$f...\" && psql -U trading_user -d stock_automation -f \"\$f\" 2>&1 | grep -v NOTICE || true; done"

# Step 5: Restart service
echo "[5/6] Restarting service..."
ssh "$VPS_USER@$VPS_HOST" "sudo systemctl restart $SERVICE_NAME"

# Step 6: Health check
echo "[6/6] Running health check..."
sleep 3
HEALTH=$(ssh "$VPS_USER@$VPS_HOST" "curl -sf http://localhost:8000/health || echo 'FAILED'")
if [ "$HEALTH" = "FAILED" ]; then
    echo "HEALTH CHECK FAILED - initiating rollback!"
    ./deployment/rollback.sh "$VPS_HOST" "$VPS_USER"
    exit 1
fi

echo ""
echo "=== Deployment Successful ==="
echo "New version: $(ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR && git rev-parse --short HEAD")"
