# Stock Automation Trading System

An open-source algorithmic trading system for Indian stock markets (NSE/BSE) with pattern detection, multi-timeframe analysis, and comprehensive risk management.

**Highlights**

- **Signals:** chart and ORB pattern detection, EMA/RSI/MACD/ADX/ATR/VWAP engines, order-book imbalance, volume profile and volume delta, FII/DII bias, market-regime detection
- **Risk & exits:** position sizing, daily drawdown limits, sector limits, kill switch, trailing and breakeven stop-losses, time- and momentum-based exits
- **Execution:** FYERS (primary) with Zerodha failover, paper-trading mode, multi-account live trading, crash recovery
- **Tooling:** backtesting engine and metrics, FastAPI backend, React + TypeScript dashboard, 100+ pytest test modules, Playwright end-to-end tests

> ⚠️ **Disclaimer:** This software is for educational and research purposes. Trading involves substantial risk of loss. It is not investment advice. Always run in paper-trading mode first; you are solely responsible for any trades it places.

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
   git clone https://github.com/soni31-dev/stockauto.git
   cd stockauto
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
stockauto/
├── backend/
│   ├── api/              # FastAPI routes
│   ├── core/             # Trading engine: indicators, patterns, risk, exits, backtesting
│   ├── services/         # Broker clients (FYERS, Zerodha), websockets, data loaders
│   ├── models/ schemas/  # Database models and API schemas
│   └── main.py           # Application entry point
├── frontend/             # React + TypeScript dashboard (Vite, Playwright e2e)
├── deployment/           # Deploy, rollback and server-hardening scripts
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
├── tests/               # Automated tests (pytest)
└── docs/                # Product plan and system specifications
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
pytest tests/ --cov=backend --cov-report=html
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

- [Product Plan](docs/Algo_Trading_Final_Product_Plan.md)
- [Complete Specification](docs/Algo_Trading_System_Complete_Specification.md)
- [Detailed Specification](docs/Algo_Trading_System_Detailed_Specification.md)
- [Disaster Recovery Runbook](deployment/disaster-recovery-runbook.md)

## ⚠️ Important Warnings

1. **NEVER commit `.env` file** - Contains sensitive credentials
2. **ALWAYS use parameterized queries** - Prevent SQL injection
3. **ALWAYS encrypt credentials** - Use Fernet before storage
4. **Test in paper trading first** - Never start with live trading
5. **Backup database regularly** - Automated backups required
6. **Monitor system logs** - Critical for issue detection
7. **Rotate keys periodically** - Security best practice

## 📄 License

Released under the [MIT License](LICENSE).

## 👥 Authors

- Amit Soni ([@soni31-dev](https://github.com/soni31-dev))

## 🤝 Contributing

Contributions are welcome. To get started:

1. Fork the repo and create a branch from `main`.
2. Make your change and add or update tests in `tests/`.
3. Run `pytest tests/ -v` (and `npm run lint` in `frontend/` for UI changes).
4. Open a pull request describing what changed and why.

For larger changes, please open an issue first to discuss the approach.

## 📞 Support

- Bug reports and feature requests: [GitHub Issues](https://github.com/soni31-dev/stockauto/issues)
