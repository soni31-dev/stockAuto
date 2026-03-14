#!/bin/bash
# Server Security Hardening Script
# Story 16.3: Security Hardening (Encryption, SSH, Firewall, SSL)
#
# Run as root on the VPS after initial setup.
# Usage: sudo bash deployment/harden-server.sh

set -euo pipefail

echo "=== Security Hardening Script ==="
echo "Date: $(date)"

# 1. SSH Hardening - Key-only authentication
echo "[1/5] Configuring SSH key-only authentication..."
SSH_CONFIG="/etc/ssh/sshd_config"
if grep -q "^PasswordAuthentication yes" "$SSH_CONFIG"; then
    sed -i 's/^PasswordAuthentication yes/PasswordAuthentication no/' "$SSH_CONFIG"
    echo "  - Password authentication disabled"
else
    echo "  - Password authentication already disabled"
fi

if grep -q "^PermitRootLogin yes" "$SSH_CONFIG"; then
    sed -i 's/^PermitRootLogin yes/PermitRootLogin prohibit-password/' "$SSH_CONFIG"
    echo "  - Root login restricted to key-only"
fi

systemctl restart sshd
echo "  - SSH service restarted"

# 2. UFW Firewall
echo "[2/5] Configuring UFW firewall..."
apt-get install -y ufw > /dev/null 2>&1

ufw default deny incoming
ufw default allow outgoing

# SSH
ufw allow 22/tcp comment 'SSH'
# HTTPS
ufw allow 443/tcp comment 'HTTPS Dashboard'
# PostgreSQL - internal only (no external access)
ufw allow from 127.0.0.1 to any port 5432 comment 'PostgreSQL internal'

ufw --force enable
echo "  - UFW enabled: ports 22, 443, 5432 (localhost only)"

# 3. fail2ban
echo "[3/5] Installing and configuring fail2ban..."
apt-get install -y fail2ban > /dev/null 2>&1

cat > /etc/fail2ban/jail.local << 'EOF'
[DEFAULT]
bantime = 3600
findtime = 600
maxretry = 5

[sshd]
enabled = true
port = ssh
filter = sshd
logpath = /var/log/auth.log
maxretry = 5
bantime = 3600
EOF

systemctl enable fail2ban
systemctl restart fail2ban
echo "  - fail2ban: 5 attempts = 1 hour ban"

# 4. TLS/SSL with Let's Encrypt
echo "[4/5] TLS setup notes:"
echo "  - Install certbot: apt install certbot python3-certbot-nginx"
echo "  - Run: certbot --nginx -d yourdomain.com"
echo "  - Auto-renewal: systemctl enable certbot.timer"

# 5. System hardening
echo "[5/5] Additional hardening..."

# Disable unused services
systemctl disable --now avahi-daemon 2>/dev/null || true

# Kernel hardening
cat >> /etc/sysctl.d/99-security.conf << 'EOF'
# Prevent IP spoofing
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.default.rp_filter = 1
# Disable ICMP redirects
net.ipv4.conf.all.accept_redirects = 0
net.ipv4.conf.default.accept_redirects = 0
# Log suspicious packets
net.ipv4.conf.all.log_martians = 1
EOF
sysctl --system > /dev/null 2>&1

echo ""
echo "=== Security Hardening Complete ==="
echo "Checklist:"
echo "  [x] SSH key-only authentication"
echo "  [x] UFW firewall (22, 443, 5432-internal)"
echo "  [x] fail2ban (5 attempts = ban)"
echo "  [ ] TLS certificate (run certbot manually)"
echo "  [x] Kernel hardening"
echo ""
echo "IMPORTANT: Verify you can SSH in with your key before closing this session!"
