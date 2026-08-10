# Database Schema Migrations

Incremental schema changes applied after initial table creation.

## Prerequisites

- PostgreSQL 15+ running with `stock_automation` database
- `accounts` table must exist (from `database/schemas/accounts.sql`)
- Default "primary" account must be seeded (from `database/seeds/default_account.sql`)

## Migration Order

Run migrations in numerical order:

```bash
psql -U trading_user -d stock_automation -f database/schemas/migrations/001_add_account_id_to_audit_log.sql
psql -U trading_user -d stock_automation -f database/schemas/migrations/002_add_account_id_to_orb_ranges.sql
```

## Idempotency

Newer migrations use `IF NOT EXISTS` checks, but **not all of them are safe to
re-run** — 009 re-adds a CHECK constraint that already exists, and 037/038
insert into `system_config (key, value, ...)`, columns that were renamed to
`parameter_name` / `parameter_value`. Do not blanket re-apply the directory.

`deployment/auto-deploy.sh` records every applied file in a `schema_migrations`
table and runs each one exactly once, so deploys are safe regardless.

## Migrations

| # | File | Description |
|---|------|-------------|
| 001 | `001_add_account_id_to_audit_log.sql` | Adds `account_id` UUID FK to `audit_log`, backfills with primary account |
| 002 | `002_add_account_id_to_orb_ranges.sql` | Adds `account_id` UUID FK to `orb_ranges`, backfills with primary account |
