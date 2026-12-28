"""Price of a token as of a time, from data-api /v2/prices-history?as_of= (5-min buckets,
latest bucket at or before the time). Used at kickoff for the close; never the final 0/1."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "provable"))
import pv

def price_at(token, ts):
    d = pv.get(f"https://data-api.polymarket.com/v2/prices-history?token_id={token}&as_of={int(ts)}")
    h = (d or {}).get("data") or []
    return h[-1]["price"] if h and h[-1]["timestamp"] <= ts else None
