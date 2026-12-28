#!/usr/bin/env bash
# Verify the locked v1 target before any test can touch a database.
set -euo pipefail
cd "$(dirname "$0")/.."
seed=${1:-1}
base=target-v1-core-locked-3
tag=target-v1-core-locked-4

# Lock 3 is already published. Only the new Loop 1 module may differ from it.
# Compare the entire checkout, including that module, to the extended lock.
if ! git rev-parse --verify --quiet "refs/tags/$base^{commit}" >/dev/null ||
   ! git rev-parse --verify --quiet "refs/tags/$tag^{commit}" >/dev/null ||
   ! git diff --quiet "refs/tags/$base" "refs/tags/$tag" -- tests/acceptance/ \
       ':(exclude)tests/acceptance/v1_core/test_loop1.py' ||
   ! git diff --quiet "refs/tags/$tag" -- tests/acceptance/ ||
   [[ -n "$(git ls-files --others --exclude-standard -- tests/acceptance/)" ]]; then
    echo "FAIL  acceptance lock (missing tag or changed tests)"
    exit 1
fi
echo "PASS  acceptance lock"

# Same local-only policy as tests/safety.py. Reject connection options that
# could override the parsed address, and never print the connection string.
if ! python3 - <<'PY'
import os
import re
from urllib.parse import urlsplit

from tests.safety import check_safe, env_from_url

try:
    url = os.environ["TEST_DATABASE_URL"]
    parts = urlsplit(url)
    if (parts.scheme != "postgresql" or parts.query or parts.fragment
            or not re.fullmatch(r"/[A-Za-z0-9_]+_test", parts.path)):
        raise ValueError()
    check_safe(env_from_url(url))
except Exception:
    raise SystemExit(1)
PY
then
    echo "FAIL  database (set TEST_DATABASE_URL to a local postgresql://.../*_test)"
    exit 1
fi
echo "PASS  database safety"

failed=0
run_tests() {
    local name=$1
    shift
    local output status=0
    output=$(python3 -m pytest -q --tb=short --show-capture=no --randomly-seed="$seed" "$@" 2>&1) || status=$?
    # Missing PostgreSQL or privileges can otherwise silently skip entire groups.
    if [[ "$name" != "full suite" && "${output##*$'\n'}" == *" skipped"* ]]; then
        status=1
    fi
    if ((status)); then
        # Keep the complete failure list even when more than 60 cases fail.
        if [[ "$output" == *"short test summary info"* ]]; then
            printf '%s\n' "$output" | awk '/short test summary info/{summary=1} summary'
        else
            printf '%s\n' "$output" | tail -60
        fi
        echo "FAIL  $name  ${output##*$'\n'}"
        failed=1
    else
        echo "PASS  $name  ${output##*$'\n'}"
    fi
}

run_tests acceptance tests/acceptance/v1_core
run_tests "full suite" tests
run_tests guards tests/test_*guard*.py tests/test_audit_invariants.py \
    tests/test_sdk_sealed.py tests/test_runtime_seal_probes.py
run_tests "migration round-trip" tests/test_migration_roundtrip.py
exit "$failed"
