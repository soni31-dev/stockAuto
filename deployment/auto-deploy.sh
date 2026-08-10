#!/bin/bash
set -e

# Production deploy hook. Invoked over SSH by .github/workflows/deploy.yml on
# every push to main.
#
# This file previously existed only on the server and was not tracked in git —
# a rebuild of the box would have silently lost it. Keep it in the repo; the
# server copy is just a checkout of this one.

APP_DIR=/opt/stock_automation
LOG_FILE=/var/log/stock-automation-deploy.log
DB_NAME=stock_automation
MIGRATIONS_DIR=$APP_DIR/database/schemas/migrations

echo "[$(date)] Deploy started" >> $LOG_FILE

cd $APP_DIR
git config --global --add safe.directory $APP_DIR 2>/dev/null

# Pull latest code
BEFORE=$(git rev-parse HEAD)
git pull origin main >> $LOG_FILE 2>&1
AFTER=$(git rev-parse HEAD)

if [ "$BEFORE" = "$AFTER" ]; then
    echo "[$(date)] No changes to deploy" >> $LOG_FILE
    echo "No changes to deploy"
    exit 0
fi

CHANGED_FILES=$(git diff --name-only $BEFORE $AFTER)

# Install new Python deps only if requirements.txt changed
if echo "$CHANGED_FILES" | grep -q "requirements.txt"; then
    echo "[$(date)] requirements.txt changed, installing deps..." >> $LOG_FILE
    source venv/bin/activate
    pip install -r requirements.txt --quiet >> $LOG_FILE 2>&1
fi

# Apply database migrations.
#
# Without this step schema changes shipped in git never reached the database.
# That is exactly how positions.exit_time went missing in production: the
# column was added in migration 047, the ORM expected it, and every query
# against Position failed until it was applied by hand.
#
# Migrations are numbered, idempotent (IF NOT EXISTS) and safe to re-run, so
# applying all of them on every deploy is cheap and keeps the DB converged.
if ls "$MIGRATIONS_DIR"/*.sql >/dev/null 2>&1; then
    echo "[$(date)] Applying migrations from $MIGRATIONS_DIR" >> $LOG_FILE
    MIGRATION_FAILED=0
    for f in $(ls "$MIGRATIONS_DIR"/*.sql | sort); do
        if sudo -u postgres psql -d "$DB_NAME" -v ON_ERROR_STOP=1 -f "$f" \
            >> $LOG_FILE 2>&1; then
            echo "[$(date)]   ok   $(basename "$f")" >> $LOG_FILE
        else
            echo "[$(date)]   FAIL $(basename "$f")" >> $LOG_FILE
            MIGRATION_FAILED=1
            break
        fi
    done
    if [ "$MIGRATION_FAILED" = "1" ]; then
        echo "[$(date)] Deploy ABORTED - migration failed, service left running on old code" >> $LOG_FILE
        echo "Deploy failed: migration error (see $LOG_FILE)" >&2
        exit 1
    fi
fi

# Rebuild frontend only if frontend files changed
if echo "$CHANGED_FILES" | grep -q "^frontend/"; then
    echo "[$(date)] Frontend changed, rebuilding..." >> $LOG_FILE
    cd frontend && npm install --silent && npm run build >> $LOG_FILE 2>&1 && cd ..
fi

# Fix ownership and restart
chown -R trading:trading $APP_DIR
systemctl restart stock-automation

# Wait for startup (FYERS TOTP auth takes ~5s)
sleep 10
if curl -sf http://localhost:8000/health > /dev/null; then
    echo "[$(date)] Deploy SUCCESS ($BEFORE -> $AFTER)" >> $LOG_FILE
    echo "Deploy successful"
else
    echo "[$(date)] Deploy FAILED - health check failed" >> $LOG_FILE
    echo "Deploy failed" >&2
    exit 1
fi
