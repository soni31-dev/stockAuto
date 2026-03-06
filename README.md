# Stock Automation Trading System

An automated algorithmic trading system for Indian stock markets (NSE/BSE) with pattern detection, multi-timeframe analysis, and comprehensive risk management.

## 🚀 Quick Start

### Prerequisites

- Ubuntu 22.04 LTS VPS with root access
- Minimum 2GB RAM, 2 CPU cores
- Static IP address (for NSE/BSE API access)
- Python 3.11+
- PostgreSQL 15+
- Redis

### Installation

1. **Clone the repository:**
   ```bash
   git clone <repository_url>
   cd stock_Automation
   ```

2. **Run VPS setup (as root):**
   ```bash
   chmod +x scripts/*.sh scripts/*.py
   sudo ./scripts/setup_vps.sh
   ```

3. **Initialize database:**
   ```bash
   sudo ./scripts/setup_database.sh
   ```

4. **Configure firewall:**
   ```bash
   sudo ./scripts/setup_firewall.sh
   ```

5. **Generate secrets:**
   ```bash
   python3 scripts/generate_secrets.py
   ```

6. **Edit configuration:**
   ```bash
   nano config/.env
   # Add your broker API keys and other credentials
   ```

7. **Install Python dependencies:**
   ```bash
   source /opt/stock_automation/venv/bin/activate
   pip install -r requirements.txt
   ```

8. **Run tests:**
   ```bash
   pytest tests/ -v
   ```

## 📁 Project Structure

```
stock_Automation/
├── database/
│   ├── schemas/          # SQL schema definitions
│   ├── migrations/       # Alembic database migrations
│   └── seeds/            # Initial seed data
├── scripts/
│   ├── setup_vps.sh     # VPS environment setup
│   ├── setup_database.sh # Database initialization
│   ├── setup_firewall.sh # Firewall configuration
│   └── generate_secrets.py # Encryption key generation
├── config/
│   ├── .env.template    # Environment variables template
│   ├── .env             # Actual credentials (DO NOT COMMIT)
│   └── systemd/         # Systemd service configuration
├── tests/               # Automated tests
├── src/                 # Application source code (TBD)
└── docs/                # Additional documentation
```

## 🔧 Configuration

### Environment Variables

Copy `config/.env.template` to `config/.env` and configure:

- **Database**: PostgreSQL connection details
- **Encryption**: Fernet key for credential encryption
- **Brokers**: FYERS and Zerodha API credentials
- **Alerts**: Telegram and Discord webhooks
- **Environment**: development/paper_trading/production

### System Configuration

150+ runtime parameters stored in PostgreSQL `system_config` table:
- Risk management settings
- Pattern detection thresholds
- Timeframe configurations
- Exit strategies

Access via dashboard UI or direct SQL queries.

## 🗄️ Database Schema

### Tables

1. **credentials**: Encrypted broker API credentials
2. **system_config**: Runtime configuration parameters
3. *(More tables will be added in subsequent stories)*

### Indexes

Optimized indexes for:
- Broker name lookups
- Configuration category queries
- Timestamp-based queries

## 🔒 Security

- **Encryption**: All credentials encrypted at rest using Fernet
- **Firewall**: UFW configured to allow only SSH (22), HTTPS (443)
- **PostgreSQL**: Accessible only from localhost
- **File Permissions**: .env file restricted to owner read/write (600)
- **SSH**: Key-based authentication recommended
- **Rate Limiting**: SSH brute-force protection enabled

## 🧪 Testing

Run automated tests:

```bash
# All tests
pytest tests/ -v

# Specific test categories
pytest tests/test_database.py -v
pytest tests/test_encryption.py -v
pytest tests/test_configuration.py -v

# With coverage
pytest tests/ --cov=src --cov-report=html
```

### Manual Testing Checklist

- [ ] Python 3.11+ installed: `python3 --version`
- [ ] PostgreSQL 15+ installed: `psql --version`
- [ ] Redis running: `redis-cli ping`
- [ ] Database connection: `psql -U trading_user -d stock_automation`
- [ ] Tables exist: `\dt` in psql
- [ ] Firewall active: `sudo ufw status verbose`
- [ ] Systemd service: `sudo systemctl status trading_system`

## 🚨 Troubleshooting

### Database Connection Issues

```bash
# Check PostgreSQL is running
sudo systemctl status postgresql

# Check database exists
sudo -u postgres psql -l | grep stock_automation

# Reset password
sudo -u postgres psql
ALTER USER trading_user PASSWORD 'new_password';
```

### Firewall Blocking Connections

```bash
# Check rules
sudo ufw status verbose

# Temporarily disable (for debugging only)
sudo ufw disable

# Re-enable
sudo ufw enable
```

### Permission Denied on Scripts

```bash
chmod +x scripts/*.sh scripts/*.py
```

## 📊 System Requirements

### Minimum Specifications

- **CPU**: 2 cores
- **RAM**: 2GB
- **Storage**: 20GB SSD
- **Network**: 10 Mbps uplink

### Recommended Specifications

- **CPU**: 4 cores
- **RAM**: 8GB
- **Storage**: 50GB SSD
- **Network**: 100 Mbps uplink

## 🔄 Key Rotation

### Rotate Fernet Encryption Key

```python
# Generate new key
python3 scripts/generate_secrets.py

# Decrypt all credentials with old key
# Re-encrypt with new key
# Update FERNET_KEY in .env
# Restart services
```

### Rotate Database Password

```bash
# Generate new password
openssl rand -base64 32

# Update PostgreSQL
sudo -u postgres psql
ALTER USER trading_user PASSWORD 'new_secure_password';

# Update .env file
nano config/.env

# Restart application
sudo systemctl restart trading_system
```

## 📝 Systemd Service Management

```bash
# Copy service file
sudo cp config/systemd/trading_system.service /etc/systemd/system/

# Reload systemd
sudo systemctl daemon-reload

# Enable on boot
sudo systemctl enable trading_system

# Start service
sudo systemctl start trading_system

# Check status
sudo systemctl status trading_system

# View logs
sudo journalctl -u trading_system -f
```

## 🏗️ Architecture

- **Deployment**: Monolithic single-server architecture
- **Database**: PostgreSQL 15+ with asyncpg driver
- **Cache**: Redis for high-speed in-memory operations
- **API**: FastAPI for REST endpoints and dashboard
- **Process Manager**: systemd with watchdog for auto-restart
- **Timezone**: IST (Asia/Kolkata) for Indian markets

## 📚 Documentation

- [Architecture Design](docs/architecture.md)
- [PRD](docs/prd.md)
- [Epic Breakdown](docs/epics.md)
- [UX Design](docs/ux-design-specification.md)

## ⚠️ Important Warnings

1. **NEVER commit `.env` file** - Contains sensitive credentials
2. **ALWAYS use parameterized queries** - Prevent SQL injection
3. **ALWAYS encrypt credentials** - Use Fernet before storage
4. **Test in paper trading first** - Never start with live trading
5. **Backup database regularly** - Automated backups required
6. **Monitor system logs** - Critical for issue detection
7. **Rotate keys periodically** - Security best practice

## 📄 License

TBD

## 👥 Authors

- Your Name

## 🤝 Contributing

TBD

## 📞 Support

For issues and questions:
- GitHub Issues: TBD
- Email: TBD
