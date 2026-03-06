#!/usr/bin/env bash
# Stock Automation - VPS Environment Setup Script
# Ubuntu 22.04 LTS
# Run as root or with sudo privileges

set -euo pipefail  # Exit on error, undefined vars, pipe failures

echo "=================================================="
echo "  Stock Automation - VPS Environment Setup"
echo "=================================================="
echo ""

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check if running as root
if [[ $EUID -ne 0 ]]; then
   echo -e "${RED}This script must be run as root or with sudo${NC}"
   exit 1
fi

echo -e "${GREEN}Step 1: Updating system packages...${NC}"
apt-get update
apt-get upgrade -y

echo -e "${GREEN}Step 2: Installing system dependencies...${NC}"
apt-get install -y \
    git \
    curl \
    wget \
    build-essential \
    software-properties-common \
    apt-transport-https \
    ca-certificates \
    gnupg \
    lsb-release \
    ufw \
    supervisor \
    htop \
    vim \
    net-tools

echo -e "${GREEN}Step 3: Installing Python 3.11+...${NC}"
add-apt-repository -y ppa:deadsnakes/ppa
apt-get update
apt-get install -y \
    python3.11 \
    python3.11-venv \
    python3.11-dev \
    python3-pip

# Set Python 3.11 as default
update-alternatives --install /usr/bin/python3 python3 /usr/bin/python3.11 1
update-alternatives --set python3 /usr/bin/python3.11

# Verify Python version
PYTHON_VERSION=$(python3 --version 2>&1) || { echo -e "${RED}✗ Python 3.11 installation failed${NC}"; exit 1; }
echo -e "${GREEN}✓ Python installed: ${PYTHON_VERSION}${NC}"

echo -e "${GREEN}Step 4: Installing PostgreSQL 15+...${NC}"
# Add PostgreSQL APT repository
sh -c 'echo "deb http://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" > /etc/apt/sources.list.d/pgdg.list'
wget --quiet -O - https://www.postgresql.org/media/keys/ACCC4CF8.asc | apt-key add -
apt-get update
apt-get install -y postgresql-15 postgresql-contrib-15

# Start and enable PostgreSQL
systemctl start postgresql
systemctl enable postgresql

# Verify PostgreSQL version
PG_VERSION=$(psql --version 2>&1) || { echo -e "${RED}✗ PostgreSQL installation failed${NC}"; exit 1; }
echo -e "${GREEN}✓ PostgreSQL installed: ${PG_VERSION}${NC}"

echo -e "${GREEN}Step 5: Installing Redis...${NC}"
apt-get install -y redis-server

# Configure Redis for production
sed -i 's/^supervised no/supervised systemd/' /etc/redis/redis.conf
sed -i 's/^bind 127.0.0.1/bind 127.0.0.1/' /etc/redis/redis.conf

# Start and enable Redis
systemctl restart redis-server
systemctl enable redis-server

# Verify Redis
REDIS_VERSION=$(redis-server --version 2>&1) || { echo -e "${RED}✗ Redis installation failed${NC}"; exit 1; }
echo -e "${GREEN}✓ Redis installed: ${REDIS_VERSION}${NC}"

echo -e "${GREEN}Step 6: Creating Python virtual environment...${NC}"
cd /opt
mkdir -p stock_automation
cd stock_automation
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip setuptools wheel

echo -e "${GREEN}✓ Virtual environment created at /opt/stock_automation/venv${NC}"

echo ""
echo -e "${GREEN}=================================================="
echo -e "  VPS Environment Setup Complete! ✓"
echo -e "==================================================${NC}"
echo ""
echo "Next steps:"
echo "1. Run ./scripts/setup_database.sh to initialize database"
echo "2. Run ./scripts/setup_firewall.sh to configure firewall"
echo "3. Create .env file from config/.env.template"
echo "4. Run ./scripts/generate_secrets.py to create encryption keys"
echo ""
