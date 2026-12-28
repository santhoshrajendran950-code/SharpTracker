"""Category-level wallet scoring for non-sports Polymarket markets.

Reusable pieces behind EXP-038 and any later Economics / Politics / Finance
port: Data API v2 paging, position rebuild, hedge/MM exclusion, freshness
from trade history, and forecast-vs-entry skill (log-loss and Brier).

Stdlib only. Wallet-level output never belongs in this repo.
"""
from .categories import CATEGORIES, CategorySpec, crypto_daily_unsupported
from .skill import brier_skill, logloss_advantage, implied_forecast

__all__ = [
    "CATEGORIES",
    "CategorySpec",
    "crypto_daily_unsupported",
    "brier_skill",
    "logloss_advantage",
    "implied_forecast",
]
