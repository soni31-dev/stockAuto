#!/usr/bin/env bash
# Stock Automation - Firewall Configuration Script
# Configures UFW (Uncomplicated Firewall) for security

set -euo pipefail

echo "=================================================="
echo "  Stock Automation - Firewall Configuration"
echo "=================================================="
echo ""

# Color codes
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Check if running as root
if [[ $EUID -ne 0 ]]; then
   echo -e "${RED}This script must be run as root or with sudo${NC}"
   exit 1
fi

echo -e "${GREEN}Step 1: Resetting UFW to default deny...${NC}"
ufw --force reset
ufw default deny incoming
ufw default allow outgoing

echo -e "${GREEN}Step 2: Allowing SSH (port 22) with rate limiting...${NC}"
# Allow SSH with rate limiting to prevent brute force
ufw limit 22/tcp comment 'SSH with rate limiting'

echo -e "${GREEN}Step 3: Allowing HTTPS (port 443)...${NC}"
ufw allow 443/tcp comment 'HTTPS for dashboard'

echo -e "${GREEN}Step 4: Configuring PostgreSQL (port 5432)...${NC}"
# Explicitly deny external PostgreSQL access as defense-in-depth
# PostgreSQL binds to localhost by default, but this ensures firewall blocks it too
ufw deny 5432/tcp comment 'Deny external PostgreSQL access'
echo -e "${YELLOW}PostgreSQL explicitly blocked from external access (localhost only)${NC}"

echo -e "${GREEN}Step 5: Enabling UFW...${NC}"
# Enable firewall
ufw --force enable

echo -e "${GREEN}Step 6: Verifying firewall rules...${NC}"
ufw status verbose

echo ""
echo -e "${GREEN}=================================================="
echo -e "  Firewall Configuration Complete! ✓"
echo -e "==================================================${NC}"
echo ""
echo "Active Rules:"
echo "  ✓ SSH (22/tcp) - Rate limited"
echo "  ✓ HTTPS (443/tcp) - Allowed"
echo "  ✓ PostgreSQL (5432) - Localhost only"
echo "  ✓ All other incoming traffic - Denied"
echo ""
echo -e "${YELLOW}⚠️  IMPORTANT: Ensure you can still SSH before disconnecting!${NC}"
echo "Test SSH connection from another terminal before closing this session."
echo ""
