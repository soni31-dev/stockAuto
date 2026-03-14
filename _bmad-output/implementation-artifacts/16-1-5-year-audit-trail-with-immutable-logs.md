# Story 16.1: 5-Year Audit Trail with Immutable Logs

Status: ready-for-dev

## Story

As a compliance officer,
I want all trading decisions stored immutably for 5 years,
So that SEBI audit requirements are met.

## Acceptance Criteria

1. Audit records in `audit_trail` table with timestamp, event_type, symbol, decision_data (JSONB), actor
2. Immutable records (no UPDATE or DELETE, enforced by database trigger)
3. Queries support filtering by date range, symbol, event type
4. Compliance report: export audit trail to CSV for date range
5. API endpoints for querying and exporting audit trail
