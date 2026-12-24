# Rollback plan: fix/audit-findings (NOT RUN)

Pre-merge commit: 52cd1e73077a65e759c70be322095c6a8f3e7335
Backup: stock_automation_pre_merge_2026-12-11_1256.dump
Merge with `git merge --no-ff`, so there is one merge commit to revert.

Run in this order. Use A alone unless the database itself is the problem.
Pushing to main deploys and restarts the service, so the push comes last.

## 0. Check for open LIVE trades (must print 0; otherwise close them first)
    ssh root@stockauto.duckdns.org "sudo -u postgres psql -d stock_automation -tAc \"select count(*) from positions where status <> 'CLOSED'\""
The order journal (var/order_journal.txt and var/archive/) is evidence of what
was sent: keep it whatever you roll back. The older code ignores it.

## (a) Stop the service and save the current state
    ssh root@stockauto.duckdns.org 'systemctl stop stock-automation && umask 077 && cd /tmp && sudo -u postgres pg_dump -Fc -Z 9 stock_automation > /root/backups/before_rollback_$(date +%F_%H%M).dump && ls -lh /root/backups'

## (c) Database: pick one
### A. Leave it alone (default)
050-061 only add tables and columns, plus config values. Skip to (b).

### B. Downgrade 061-050 (keeps all trades; the scripts are in the repo)
Before reverting main: the revert removes them from the server.
Shows what it will undo, then does it:
    ssh root@stockauto.duckdns.org 'cd /opt/stock_automation && scripts/downgrade_db.sh 049 && scripts/downgrade_db.sh 049 --yes'
What 050-061 stored moves to the migration_archive schema, and comes back if they are applied again.

### C. Restore the dump (loses everything recorded after the backup)
Not `pg_restore --clean`: it fails, because 051-054 add foreign keys to accounts.
Restores into a new DB and swaps names; the old DB is kept.
    ssh root@stockauto.duckdns.org 'set -e; cd /tmp; F=/root/backups/stock_automation_pre_merge_2026-12-11_1256.dump
      echo "98ee1cf453dc2c428ec9827b8dec9c5087110b191b21a971de1f4909646eae3c  $F" | sha256sum -c
      sudo -u postgres createdb -O trading_user stock_automation_new
      sudo -u postgres pg_restore --exit-on-error -d stock_automation_new < $F
      sudo -u postgres psql -v ON_ERROR_STOP=1 -c "ALTER DATABASE stock_automation RENAME TO stock_automation_bad" -c "ALTER DATABASE stock_automation_new RENAME TO stock_automation"'

## (b) Revert main (this also deploys, rebuilds the dashboard and restarts)
    cd /Users/amit/Documents/stock_Automation-claude
    git fetch origin
    git switch -c rollback-audit origin/main
    git revert -m 1 <MERGE_COMMIT_SHA>
    git diff --stat 52cd1e73077a65e759c70be322095c6a8f3e7335    # must be empty
    git push origin rollback-audit:main

## (d) Confirm healthy (if the deploy did not start it: systemctl start stock-automation)
    ssh root@stockauto.duckdns.org 'systemctl start stock-automation; sleep 15; systemctl is-active stock-automation; git -C /opt/stock_automation log --oneline -1; curl -sf http://localhost:8000/health; tail -5 /var/log/stock-automation-deploy.log; journalctl -u stock-automation --since "-2 min" -p warning --no-pager | tail'

## Merging again later
After A, the migrations stay recorded and are skipped. After B or C they run again.
Either way, revert the revert commit first, or git will think it is already merged.

# Rolling back past migration 063 (exit settings)

Check the recovery of new-format orders first. From 063 on, a saved live order
request carries `target_r` and `trailing_enabled`, and older code rebuilds it
with `LiveTradeRequest(**request)` (services/order_recovery.py), which fails on
keys it doesn't know. Before rolling back the code, this must print 0:

    ssh root@stockauto.duckdns.org "sudo -u postgres psql -d stock_automation -tAc \"select count(*) from order_intents where request ? 'target_r' and (status in ('CREATED','SENDING','ACCEPTED','UNKNOWN') or quarantined)\""

If it doesn't, resolve those orders in the running app before rolling back.
