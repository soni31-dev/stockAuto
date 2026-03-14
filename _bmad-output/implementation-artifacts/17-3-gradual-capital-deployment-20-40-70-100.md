# Story 17.3: Gradual Capital Deployment (20%->40%->70%->100%)

Status: ready-for-dev

## Story

As a trader,
I want to gradually increase capital deployment per account from 20% to 100%,
So that I can phase in each account independently based on its performance.

## Acceptance Criteria

1. Phase 1 (Week 1-2): 20% capital, max 1 position
2. Phase 2 (Week 3-4): 40% capital, max 2 positions (if Phase 1 profitable)
3. Phase 3 (Week 5-8): 70% capital, max 3 positions (if Phase 2 profitable)
4. Phase 4 (Week 9+): 100% capital (if Phase 3 profitable)
5. Manual approval via Dashboard to advance phases
6. Revert to previous phase if current phase unprofitable
7. Per-account deployment phase tracking
