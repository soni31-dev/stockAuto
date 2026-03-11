# Sprint Change Proposal — Multi-Account Foundation

**Date:** 2026-03-09
**Proposed By:** Amit
**Scope Classification:** Major
**Status:** Approved

---

## Section 1: Issue Summary

**Problem Statement:** The trading system is architected for single-broker-account execution. Amit trades from up to 5 FYERS demat accounts with different capital amounts. Without multi-account support, he would need 5 separate system deployments — defeating the purpose of having a unified analysis engine.

**Trigger:** Real-world requirement — Amit trades from multiple FYERS accounts and wants one platform managing all accounts with shared analysis and independent execution.

**Timing:** Optimal — Epics 1-3 (infrastructure, pattern detection, confidence scoring) are complete. Epic 4 (risk management) has not started. The analysis engine (Epics 2-3) requires zero changes.

**Design Intent:** One brain (shared analysis), multiple hands (independent execution per account).

---

## Section 2: Impact Analysis

### Epic Impact Summary

| Epic | Status | Impact | Change |
|------|--------|--------|--------|
| Epic 1 | Done | HIGH | Story 1.3 (Zerodha) archived. Epic refactored via new Epic 3A |
| Epic 2 | Done | NONE | Shared analysis — unchanged |
| Epic 3 | Done | NONE | Shared analysis — unchanged |
| **Epic 3A** | **NEW** | **NEW** | **Multi-Account Foundation — 6 stories** |
| Epic 4 | Backlog | HIGH | All 8 stories scoped to per-account risk management |
| Epic 5 | Backlog | LOW | Stories 5.3, 5.4 get minor per-account scoping |
| Epics 6-9 | Backlog | NONE | Shared analysis — unchanged |
| Epic 10 | Backlog | MEDIUM | All 8 stories get per-account exit execution |
| Epic 11 | Backlog | LOW | Story 11.3 gets per-account execution scoping |
| Epic 12 | Backlog | LOW | Story 12.5 gets per-account exit scoping |
| Epic 13 | Backlog | NONE | Shared analysis — unchanged |
| Epic 14 | Backlog | HIGH | Login moved to 3A, multi-account views, per-account config tabs, per-account + global kill switch |
| Epic 15 | Backlog | LOW | Minor account-awareness note |
| Epic 16 | Backlog | MEDIUM | Audit trail + error handling get account_id scoping |
| Epic 17 | Backlog | MEDIUM | Per-account paper trading simulation and phased deployment |

### Artifact Impact Summary

| Artifact | Changes |
|----------|---------|
| **Epics document** | New Epic 3A (6 stories), Story 1.3 archived, Epics 4/10/14 stories modified, FR Coverage Map updated |
| **PRD** | Project context updated, Out of Scope clarified, FR-0.0.4 removed, FR-0.0.7 updated, Zerodha references removed, DB schema updated, NFR-P2 updated |
| **Architecture** | 12 Zerodha references removed, project structure updated, 6 new multi-account architectural decisions added |
| **UX Design** | Navigation updated, Login + Accounts screens added, Dashboard multi-account glance, per-account kill switch, positions table with Account column |
| **Sprint Status** | Epics 1-3 marked done, Story 1.3 archived, Epic 3A added to backlog |

### Key Decision: Zerodha Failover Removed

Zerodha Kite Connect failover (Story 1.3, FR-0.0.4) is removed entirely:
- All 5 accounts are FYERS — per-account Zerodha failover adds excessive complexity
- FYERS provides TBT feeds, 50-level DOM, and WebSocket infrastructure already built
- Can be reconsidered as a separate epic in the future if needed

---

## Section 3: Recommended Approach

**Selected: Hybrid (Direct Adjustment + MVP Review)**

1. **Create new Epic 3A: Multi-Account Foundation** — 6 stories between Epic 3 (done) and Epic 4 (not started)
2. **Remove Story 1.3** — Archive Zerodha failover
3. **Modify Epics 4-17 in-place** — Add account_id scoping to execution stories
4. **Refactor Epic 1 code via Epic 3A** — Not a rework of Epic 1, but new stories that refactor broker auth, order WebSocket, and DB schema
5. **Default account_id for test migration** — Preserves all 733 existing tests
6. **Update all planning artifacts** — PRD, Architecture, UX, Sprint Status

**Why this works:**
- Optimal timing — execution epics haven't started
- Analysis engine (Epics 2-3) completely unaffected
- New epic is self-contained and testable
- Backward-compatible migration path for existing tests

---

## Section 4: Detailed Change Proposals

### 4.1 Epics Document Changes (Proposals 1-6)

**Proposal 1 — Epic 1:** Description updated (remove Zerodha), Story 1.3 archived with rationale
**Proposal 2 — New Epic 3A:** 6 stories defined:
- 3A.1: Accounts Table and Account Management API
- 3A.2: Multi-Account FYERS Authentication
- 3A.3: Per-Account Order WebSocket Connections
- 3A.4: Account-Scoped Database Schema Migration
- 3A.5: Per-Account Configuration System
- 3A.6: Login Page and Account Management Dashboard

**Proposal 3 — Epic 4:** All 8 stories updated for per-account risk management with account isolation
**Proposal 5 — Epics 5, 10-12, 15-17:** Account scoping added to execution stories; analysis epics untouched
**Proposal 6 — FR Coverage Map:** Updated with Epic 3A, Zerodha removal, account-scoped annotations

### 4.2 PRD Changes (Proposal 7)

- Project Context: "one FYERS broker account" → "up to 5 FYERS broker accounts"
- Out of Scope: Multi-tenancy clarified (multi-account ≠ multi-tenancy)
- FR-0.0.4: Marked REMOVED with rationale
- FR-0.0.7: Updated for per-account order WebSocket (up to 5 concurrent)
- Database Schema: `accounts` and `account_config` tables added; `account_id` FK on trades/orders/positions
- NFR-P2: Order WebSocket throughput updated for 5 accounts
- Tech Stack: Zerodha/kiteconnect removed throughout

### 4.3 Architecture Changes (Proposal 8)

- 12 Zerodha references removed across tech stack, constraints, .env, Settings class, project structure, pip install
- Project structure: `zerodha_client.py` → `account_manager.py`
- 6 new architectural decisions: Account Isolation Model, Account-Scoped DB Queries, Per-Account Order Execution, Configuration Hierarchy, Per-Account API Endpoints, WebSocket Connection Strategy

### 4.4 UX Design Changes (Proposal 9)

- Navigation: Accounts screen added, header shows per-account status dots
- New screens: Login (/login), Accounts (/accounts)
- Dashboard: Account health panel replaces single system health, positions table gains Account column
- Kill switch: Per-account stop/resume + global "STOP ALL"
- 3-second glance: Updated for multi-account status verification

### 4.5 Sprint Status Changes (Proposal 10)

- Epics 1-3: Marked `done`
- Story 1.3: Marked `archived`
- Epic 3A: 6 stories added in `backlog`

---

## Section 5: Implementation Handoff

**Change Scope: Major** — Fundamental architectural shift from single-account to multi-account.

**Handoff Plan:**

1. **Architect (already done in this workflow):** Updated Architecture document with 6 new decisions, project structure, and patterns
2. **SM / Create-Story:** Create detailed story files for Epic 3A stories (3A.1 → 3A.6) using `create-story` workflow
3. **Dev:** Implement Epic 3A stories in dependency order:
   - 3A.1 (accounts table) → 3A.2 (auth) + 3A.4 (schema migration)
   - 3A.2 → 3A.3 (order WebSocket)
   - 3A.4 → 3A.5 (config system)
   - 3A.1 + 3A.2 → 3A.6 (UI)
4. **QA/Review:** Code review after each story, verify 733+ tests still pass

**Success Criteria:**
- All 733 existing tests pass after Epic 3A completion (backward compatibility via default account)
- Can connect 2+ FYERS accounts and see independent positions/P&L
- One account hitting daily loss limit does not stop other accounts
- Login page works and redirects to multi-account Dashboard
- Per-account + global kill switch functional

**Next Action:** Run `/bmad-bmm-create-story` for Story 3A.1 to begin implementation.

---

*Generated by Correct Course workflow on 2026-03-09*
*Sprint Change Proposal approved by Amit*
