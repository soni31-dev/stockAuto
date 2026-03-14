# Story 16.3: Security Hardening (Encryption, SSH, Firewall, SSL)

Status: ready-for-dev

## Story

As a security engineer,
I want the system secured against unauthorized access and data breaches,
So that credentials and trading data are protected.

## Acceptance Criteria

1. SSH key-only authentication enforced
2. UFW firewall: ports 22, 443, 5432 (internal only)
3. fail2ban: block after 5 failed SSH attempts
4. Fernet encryption for all broker credentials in database
5. HTTPS/TLS 1.2+ enforced for dashboard
6. API rate limiting (100 req/min)
