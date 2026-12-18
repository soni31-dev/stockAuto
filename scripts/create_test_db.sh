#!/bin/bash
# Build the schema in an EMPTY local test database.
#
#   createdb stock_automation_test
#   TEST_DATABASE_URL=postgresql://user@localhost:5432/stock_automation_test \
#     scripts/create_test_db.sh
#
# Refuses anything that isn't a localhost database whose name ends in _test.
set -euo pipefail
cd "$(dirname "$0")/.."
URL="${TEST_DATABASE_URL:?set TEST_DATABASE_URL}"
[[ "$URL" =~ ^postgresql://([^@/]*@)?(localhost|127\.0\.0\.1)(:[0-9]+)?/[A-Za-z0-9_]+_test$ ]] || {
    echo "Refusing: TEST_DATABASE_URL must be a localhost database named *_test" >&2; exit 1; }

# init_db.sql is left out on purpose: it does '\c stock_automation', which
# would switch to the real database. Some old migrations fail on a fresh
# schema (see auto-deploy.sh), so errors are reported, not fatal.
for f in database/schemas/{accounts,account_config,credentials,system_config,daily_watchlist,event_calendar,fii_dii_bias_log,fii_dii_data,market_regime_log,orb_ranges,positions,stock_selection_log}.sql \
         database/migrations/*.sql database/schemas/migrations/*.sql; do
    if grep -qE '^\s*\\(c|connect)\b' "$f"; then echo "skipped $f (switches database)"; continue; fi
    psql "$URL" -q -f "$f" 2>&1 | grep -E 'ERROR' | sed "s|^|$(basename "$f"): |" || true
done
echo "tables: $(psql "$URL" -Atc "select count(*) from information_schema.tables where table_schema='public'")"
