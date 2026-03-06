#!/usr/bin/env bash
# Stock Automation - Database Initialization Script
# Creates database, user, and schema

set -euo pipefail

echo "=================================================="
echo "  Stock Automation - Database Setup"
echo "=================================================="
echo ""

# Color codes
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Database configuration
DB_NAME="stock_automation"
DB_USER="trading_user"
DB_PASSWORD="${DB_PASSWORD:-$(openssl rand -base64 32)}"

echo -e "${GREEN}Step 1: Creating PostgreSQL database and user...${NC}"

# Run as postgres user
sudo -u postgres psql <<EOF
-- Create user if not exists
DO \$\$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_user WHERE usename = '${DB_USER}') THEN
        CREATE USER ${DB_USER} WITH PASSWORD '${DB_PASSWORD}';
    END IF;
END
\$\$;

-- Create database if not exists
SELECT 'CREATE DATABASE ${DB_NAME} OWNER ${DB_USER}'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${DB_NAME}')\gexec

-- Grant privileges
GRANT ALL PRIVILEGES ON DATABASE ${DB_NAME} TO ${DB_USER};

\c ${DB_NAME}

-- Grant schema permissions
GRANT ALL ON SCHEMA public TO ${DB_USER};
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO ${DB_USER};
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO ${DB_USER};
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO ${DB_USER};
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO ${DB_USER};

-- Enable extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Set timezone to IST
ALTER DATABASE ${DB_NAME} SET timezone TO 'Asia/Kolkata';
EOF

echo -e "${GREEN}✓ Database and user created${NC}"

echo -e "${GREEN}Step 2: Running schema initialization...${NC}"

# Determine script directory and project root
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

# Validate schema files exist
for schema_file in init_db.sql credentials.sql system_config.sql; do
    if [[ ! -f "${PROJECT_ROOT}/database/schemas/${schema_file}" ]]; then
        echo -e "${YELLOW}✗ Schema file not found: database/schemas/${schema_file}${NC}"
        echo "Ensure you are running from the project root or schema files exist."
        exit 1
    fi
done

# Run init_db.sql
sudo -u postgres psql -d ${DB_NAME} -f "${PROJECT_ROOT}/database/schemas/init_db.sql"

# Run credentials.sql
sudo -u postgres psql -d ${DB_NAME} -f "${PROJECT_ROOT}/database/schemas/credentials.sql"
echo -e "${GREEN}✓ credentials table created${NC}"

# Run system_config.sql
sudo -u postgres psql -d ${DB_NAME} -f "${PROJECT_ROOT}/database/schemas/system_config.sql"
echo -e "${GREEN}✓ system_config table created with initial parameters${NC}"

echo ""
echo -e "${GREEN}=================================================="
echo -e "  Database Setup Complete! ✓"
echo -e "==================================================${NC}"
echo ""
echo "Database credentials:"
echo "  DB_NAME: ${DB_NAME}"
echo "  DB_USER: ${DB_USER}"
echo "  DB_PASSWORD: ${DB_PASSWORD}"
echo ""
echo -e "${YELLOW}⚠️  IMPORTANT: Save these credentials securely!${NC}"
echo "Add to .env file:"
echo "  DB_NAME=${DB_NAME}"
echo "  DB_USER=${DB_USER}"
echo "  DB_PASSWORD=${DB_PASSWORD}"
echo ""
echo "Test connection:"
echo "  psql -U ${DB_USER} -d ${DB_NAME} -h localhost"
echo ""
