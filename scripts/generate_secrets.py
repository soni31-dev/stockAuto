#!/usr/bin/env python3
"""
Stock Automation - Secrets Generation Script
Generates Fernet encryption keys and secure passwords
"""

import os
import sys
from cryptography.fernet import Fernet
import secrets
import string


def generate_fernet_key() -> str:
    """Generate a Fernet encryption key."""
    return Fernet.generate_key().decode('utf-8')


def generate_password(length: int = 32) -> str:
    """Generate a secure random password."""
    alphabet = string.ascii_letters + string.digits + string.punctuation
    # Ensure password has at least one of each type
    password = [
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.digits),
        secrets.choice(string.punctuation),
    ]

    # Fill the rest
    password += [secrets.choice(alphabet) for _ in range(length - 4)]

    # Shuffle
    secrets.SystemRandom().shuffle(password)
    return ''.join(password)


def main():
    """Main execution."""
    print("=" * 60)
    print("  Stock Automation - Secrets Generation")
    print("=" * 60)
    print()

    # Generate Fernet key
    fernet_key = generate_fernet_key()
    print(f"✓ Fernet Encryption Key Generated:")
    print(f"  FERNET_KEY={fernet_key}")
    print()

    # Generate database password
    db_password = generate_password(32)
    print(f"✓ Database Password Generated:")
    print(f"  DB_PASSWORD={db_password}")
    print()

    # Check if .env file exists
    env_file = "config/.env"
    if os.path.exists(env_file):
        print(f"⚠️  WARNING: {env_file} already exists!")
        response = input("Do you want to update it? (y/N): ")
        if response.lower() != 'y':
            print("Aborted. No files modified.")
            return

    # Create or update .env file
    env_content = f"""# Stock Automation - Environment Configuration
# Generated: {os.popen('date').read().strip()}
# ⚠️  NEVER commit this file to version control!

# Database Configuration
DB_HOST=localhost
DB_PORT=5432
DB_NAME=stock_automation
DB_USER=trading_user
DB_PASSWORD={db_password}

# Encryption
FERNET_KEY={fernet_key}

# Environment
ENVIRONMENT=development  # development, paper_trading, production

# API Configuration (to be added in later stories)
FYERS_APP_ID=
FYERS_SECRET_KEY=
ZERODHA_API_KEY=
ZERODHA_API_SECRET=

# Telegram/Discord Alerts (to be added in later stories)
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
DISCORD_WEBHOOK_URL=
"""

    # Write to file
    os.makedirs("config", exist_ok=True)
    with open(env_file, 'w') as f:
        f.write(env_content)

    # Set secure permissions (owner read/write only)
    os.chmod(env_file, 0o600)

    print(f"✓ Secrets written to {env_file}")
    print(f"✓ File permissions set to 600 (owner read/write only)")
    print()
    print("=" * 60)
    print("  Secrets Generation Complete! ✓")
    print("=" * 60)
    print()
    print("⚠️  IMPORTANT:")
    print("  1. Keep these secrets secure and never commit to git")
    print("  2. Backup your .env file in a secure location")
    print("  3. Rotate keys periodically for security")
    print()
    print("To test encryption:")
    print(f"  python3 -c \"from cryptography.fernet import Fernet; f = Fernet('{fernet_key}'.encode()); print(f.encrypt(b'test'))\"")
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nAborted by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        sys.exit(1)
