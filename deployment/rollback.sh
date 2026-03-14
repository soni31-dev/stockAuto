#!/bin/bash
# Rollback script for stock_Automation
# Story 16.4: Deployment Automation with Runbooks
#
# Usage: ./deployment/rollback.sh [VPS_HOST] [VPS_USER]

set -euo pipefail

VPS_HOST="${1:-localhost}"
VPS_USER="${2:-trading}"
APP_DIR="/opt/stock_automation"
SERVICE_NAME="stock-automation"

echo "=== Rolling Back stock_Automation ==="
echo "Host: $VPS_USER@$VPS_HOST"
echo "Date: $(date)"
echo ""

# Get previous version
PREV_VERSION=$(ssh "$VPS_USER@$VPS_HOST" "cat $APP_DIR/.rollback_version 2>/dev/null || echo ''")

if [ -z "$PREV_VERSION" ] || [ "$PREV_VERSION" = "no-previous" ]; then
    echo "ERROR: No rollback version found. Cannot rollback."
    exit 1
fi

echo "Rolling back to: $PREV_VERSION"

# Checkout previous version
ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR && git checkout $PREV_VERSION"

# Reinstall dependencies
ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR && pip install -r requirements.txt --quiet"

# Restart service
ssh "$VPS_USER@$VPS_HOST" "sudo systemctl restart $SERVICE_NAME"

# Verify
sleep 3
HEALTH=$(ssh "$VPS_USER@$VPS_HOST" "curl -sf http://localhost:8000/health || echo 'FAILED'")
if [ "$HEALTH" = "FAILED" ]; then
    echo "ROLLBACK HEALTH CHECK FAILED - manual intervention required!"
    exit 1
fi

echo ""
echo "=== Rollback Successful ==="
echo "Reverted to: $(ssh "$VPS_USER@$VPS_HOST" "cd $APP_DIR && git rev-parse --short HEAD")"
