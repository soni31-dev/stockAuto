# Story 16.4: Deployment Automation with Runbooks

Status: ready-for-dev

## Story

As a system operator,
I want automated deployment scripts and disaster recovery runbooks,
So that I can deploy updates and recover from failures quickly.

## Acceptance Criteria

1. deploy.sh: SSH, pull, migrate, restart, health check
2. rollback.sh: revert to previous version
3. GitHub Actions CI/CD pipeline for tests
4. Disaster recovery runbook
5. systemd service file for auto-restart
