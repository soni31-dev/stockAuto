"""Config resolution service for per-account configuration overrides.

Implements two-level configuration hierarchy:
- Level 1 (Shared): system_config table — analysis params, pattern settings, indicators
- Level 2 (Per-Account): account_config table — capital, risk %, position limits

Resolution: account_config overrides system_config for per-account parameters only.
"""

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.account_config import AccountConfig


# Per-account parameters are defined in code — a small, well-defined set.
# These are the only parameters that can be overridden per-account.
PER_ACCOUNT_PARAMETERS = [
    "capital_amount",
    "risk_per_trade_pct",
    "daily_loss_limit_pct",
    "max_symbol_allocation_pct",
    "max_open_positions",
    "sl_atr_multiplier_5m",
    "sl_atr_multiplier_15m",
    "sl_atr_multiplier_1h",
    "trailing_sl_activation_r",
    "trailing_sl_lock_pct",
    "trailing_sl_modification_threshold_pct",
    "new_trade_cutoff_time",
    "auto_squareoff_time",
    "auto_squareoff_warning_minutes",
]


class ConfigResolver:
    """Resolves effective configuration by merging account overrides with system defaults."""

    def get_per_account_parameters(self) -> list[str]:
        """Return list of parameter names that can be overridden per-account."""
        return list(PER_ACCOUNT_PARAMETERS)

    async def get_effective_config(
        self, account_id: str, parameter_name: str, db: AsyncSession
    ) -> str | None:
        """Get effective value: account_config override > system_config default.

        For per-account parameters, checks account_config first, then falls back
        to system_config. For shared parameters, always returns from system_config.
        """
        if parameter_name in PER_ACCOUNT_PARAMETERS:
            # Check for account-specific override
            stmt = select(AccountConfig).where(
                AccountConfig.account_id == account_id,
                AccountConfig.parameter_name == parameter_name,
            )
            result = await db.execute(stmt)
            override = result.scalar_one_or_none()
            if override is not None:
                return override.parameter_value

        # Fall back to system_config
        stmt = text(
            "SELECT parameter_value FROM system_config WHERE parameter_name = :name"
        )
        result = await db.execute(stmt, {"name": parameter_name})
        row = result.scalar_one_or_none()
        return row if row is not None else None

    async def get_all_effective_config(
        self, account_id: str, db: AsyncSession
    ) -> list[dict]:
        """Get all per-account params with effective values (overrides + defaults).

        Returns a list of dicts with parameter_name, effective_value, source,
        data_type, default_value, min_value, max_value.
        """
        # Get all account overrides for this account
        stmt = select(
            AccountConfig.parameter_name, AccountConfig.parameter_value, AccountConfig.data_type,
        ).where(AccountConfig.account_id == account_id)
        result = await db.execute(stmt)
        overrides = {row.parameter_name: row for row in result.all()}

        # Get system_config entries for per-account parameters
        placeholders = ", ".join(f":p{i}" for i in range(len(PER_ACCOUNT_PARAMETERS)))
        stmt = text(
            f"SELECT parameter_name, parameter_value, data_type, default_value, "
            f"min_value, max_value FROM system_config "
            f"WHERE parameter_name IN ({placeholders})"
        )
        params = {f"p{i}": name for i, name in enumerate(PER_ACCOUNT_PARAMETERS)}
        result = await db.execute(stmt, params)
        system_defaults = {row.parameter_name: row for row in result.all()}

        params = []
        for param_name in PER_ACCOUNT_PARAMETERS:
            override = overrides.get(param_name)
            sys_default = system_defaults.get(param_name)

            if override is not None:
                effective_value = override.parameter_value
                source = "account_override"
                data_type = override.data_type
            elif sys_default is not None:
                effective_value = sys_default.parameter_value
                source = "system_default"
                data_type = sys_default.data_type
            else:
                continue

            entry = {
                "parameter_name": param_name,
                "effective_value": effective_value,
                "source": source,
                "data_type": data_type,
                "default_value": sys_default.default_value if sys_default else None,
                "min_value": float(sys_default.min_value) if sys_default and sys_default.min_value is not None else None,
                "max_value": float(sys_default.max_value) if sys_default and sys_default.max_value is not None else None,
            }
            params.append(entry)

        return params
