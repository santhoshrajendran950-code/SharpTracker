"""Non-sports category configs, matching production/macro.py.

Skill is category-specific: a sports sharp's Fed bet is not signal. Crypto
*daily* markets are flagged unsupported — EXP-013 found the population is
market makers (PORTING-TO-OTHER-MARKETS.md §5, LEDGER 013).
"""
from __future__ import print_function

# Same tags and leaderboard keys as production/macro.py.
CATEGORIES = {
    "ECONOMICS": {
        "tags": ["economy", "fed-rates", "economic-policy"],
        "leaderboard": "ECONOMICS",
        "pool": 300,
        "min_pnl": 50_000,
        "store": "economics",
    },
    "POLITICS": {
        "tags": ["politics", "geopolitics"],
        "leaderboard": "POLITICS",
        "pool": 500,
        "min_pnl": 250_000,
        "store": "politics",
    },
    "FINANCE": {
        "tags": ["finance"],
        "leaderboard": "FINANCE",
        "pool": 200,
        "min_pnl": 50_000,
        "store": "finance",
    },
    "CRYPTO": {
        "tags": ["crypto"],
        "leaderboard": "CRYPTO",
        "pool": 500,
        "min_pnl": 250_000,
        "store": "crypto",
        # Long-dated crypto is allowed; dailies are not. See crypto_daily_unsupported.
        "dailies_unsupported": True,
    },
}

UNSUPPORTED = {
    "CRYPTO_DAILY": (
        "Crypto daily BTC/ETH markets are unsupported: EXP-013 found the "
        "top holders are market makers (sub-1% hold on enormous volume). "
        "See production/PORTING-TO-OTHER-MARKETS.md §5."
    ),
}


class CategorySpec(object):
    def __init__(self, name, tags, store, leaderboard=None, pool=0, min_pnl=0,
                 dailies_unsupported=False):
        self.name = name
        self.tags = list(tags)
        self.store = store
        self.leaderboard = leaderboard or name
        self.pool = pool
        self.min_pnl = min_pnl
        self.dailies_unsupported = dailies_unsupported

    @classmethod
    def from_name(cls, name):
        key = (name or "").upper()
        alias = {"ECON": "ECONOMICS", "MACRO": "ECONOMICS", "RATES": "ECONOMICS",
                 "POL": "POLITICS", "POLITICS/GEOPOLITICS": "POLITICS"}
        key = alias.get(key, key)
        if key in ("CRYPTO_DAILY", "CRYPTO-DAILY", "CRYPTODAILY"):
            raise ValueError(UNSUPPORTED["CRYPTO_DAILY"])
        if key not in CATEGORIES:
            raise ValueError("unknown category %r; known: %s"
                             % (name, ", ".join(sorted(CATEGORIES))))
        c = CATEGORIES[key]
        return cls(key, c["tags"], c["store"], c.get("leaderboard"),
                   c.get("pool", 0), c.get("min_pnl", 0),
                   c.get("dailies_unsupported", False))


def crypto_daily_unsupported(event, now_ts=None):
    """True when a crypto event resolves inside ~36h — the daily strike lane."""
    tags = {(t.get("slug") if isinstance(t, dict) else t)
            for t in (event.get("tags") or [])}
    title = (event.get("title") or "").lower()
    slug = (event.get("slug") or "").lower()
    cryptoish = bool(tags & {"crypto", "bitcoin", "ethereum", "btc", "eth"}) \
        or "bitcoin" in title or "ethereum" in title \
        or slug.startswith("btc-") or slug.startswith("eth-")
    if not cryptoish:
        return False
    # Daily strike ladders: "Bitcoin above 112K on September 15"
    daily_words = ("above", "below", "hit", "price on", "up or down")
    if any(w in title for w in daily_words) and any(
            x in title for x in ("bitcoin", "btc", "ethereum", "eth")):
        return True
    return False


def category_of_event(event, allowed=None):
    """One category per event, most specific first (macro.PRIORITY)."""
    tags = {(t.get("slug") if isinstance(t, dict) else t)
            for t in (event.get("tags") or [])}
    order = ["ECONOMICS", "CRYPTO", "FINANCE", "POLITICS"]
    for name in order:
        if allowed and name not in allowed:
            continue
        if tags & set(CATEGORIES[name]["tags"]):
            return name
    return None
