-- Stock Automation Trading System
-- Initial Database Schema
-- Version: 1.0.0
-- Date: 2026-03-07

-- Enable required extensions
-- Note: gen_random_uuid() is built-in since PostgreSQL 13+
-- pgcrypto provides additional crypto functions if needed
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Create database (run as postgres superuser)
-- This script assumes database 'stock_automation' already exists
-- Run: CREATE DATABASE stock_automation; as postgres user first

-- Set timezone to IST for Indian market
SET timezone = 'Asia/Kolkata';

-- Create application user (if not exists)
-- Run as postgres superuser:
-- CREATE USER trading_user WITH PASSWORD 'your_secure_password';
-- GRANT ALL PRIVILEGES ON DATABASE stock_automation TO trading_user;
-- ALTER DATABASE stock_automation OWNER TO trading_user;

-- Connect to the database
\c stock_automation

-- Grant schema permissions
GRANT ALL ON SCHEMA public TO trading_user;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO trading_user;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO trading_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO trading_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO trading_user;
