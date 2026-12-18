#!/bin/bash
# Undo database migrations newer than a given number, newest first.
#
#   scripts/downgrade_db.sh 049          # show what would be undone
#   scripts/downgrade_db.sh 049 --yes    # do it
#
# Stop the app first. On the server this runs psql as postgres; elsewhere set
# PSQL, e.g. PSQL="psql postgresql://me@localhost/x_test".
set -euo pipefail
cd "$(dirname "$0")/.."
TARGET="${1:?usage: $0 <last migration to keep, e.g. 049> [--yes]}"
[[ "$TARGET" =~ ^[0-9]{3}$ ]] || { echo "Not a migration number: $TARGET" >&2; exit 2; }
PSQL="${PSQL:-sudo -u postgres psql -d stock_automation}"

# From the database, not the directory: only undo what was applied.
applied=$($PSQL -XAtc "SELECT filename FROM schema_migrations \
    WHERE left(filename, 3) > '$TARGET' ORDER BY filename DESC")
[ -n "$applied" ] || { echo "Nothing to undo: already at $TARGET or earlier."; exit 0; }

for f in $applied; do
    [ -f "database/schemas/migrations/down/$f" ] || { echo "No downgrade for $f; nothing was changed" >&2; exit 1; }
    echo "will undo: $f"
done
[ "${2:-}" = "--yes" ] || { echo "Add --yes to do it."; exit 0; }

# All in ONE transaction (-1): if any step fails, none is undone. Each file wraps
# itself in BEGIN/COMMIT, which would end the transaction early, so those lines go.
{ for f in $applied; do
    grep -vE '^(BEGIN|COMMIT);[[:space:]]*$' "database/schemas/migrations/down/$f"
done; } | $PSQL -X -q -1 -v ON_ERROR_STOP=1
for f in $applied; do
    echo "undone:    $f"
done
