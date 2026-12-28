# Copycat and linked-wallet filter

Ensemble consensus (`check.mark_consensus`, EXP-034 `mark_xgate`, `macro.py`,
`catalyst.py`) used to count distinct wallets. A copycat cascade or a
same-owner multi-wallet cluster therefore looked like several independent
sharps. `production/independence.py` collapses those linked wallets to one
vote.

## What counts as a copycat

Detection is behavioral, from trade history, and directional.

1. An **entry** is the wallet's first buy on a market and outcome. Later adds
   do not move the clock. Sells are ignored.
2. Wallet B **follows** wallet A on that market/outcome when B's entry lands
   after A's and inside `LAG_S` (default 15 minutes).
3. Entries within `SIMULTANEOUS_S` (default 5 seconds) are simultaneous
   arrivals, not a follow. Two sharps who buy the same side at the same time
   stay two votes.
4. B is a copycat of A only when all of these hold:
   - they share at least `MIN_SHARED` market/outcome entries (default 3)
   - B followed A on at least `MIN_FOLLOW_EVENTS` of them (default 3)
   - B's follow rate is at least `MIN_FOLLOW_RATE` (default 0.70)
   - the timing is asymmetric: `follow_rate(B of A) - follow_rate(A of B)`
     is at least `MIN_ASYMMETRY` (default 0.40)

The leader keeps the vote. The follower is collapsed into the leader's
cluster. Both wallets are never discarded. A pair that takes turns leading
is left unlinked.

Cascades union: if C copies B and B copies A, all three are one vote, and
the representative is the wallet nobody in the cluster copies.

## External clusters

Optional owner labels from Dune, Arkham, or a CSV (`wallet,cluster_id`)
union with the behavioral links. Same-owner wallets are one vote even when
their entries are not lagged copies.

## Live counting

Sports scans do not fetch extra trade history. If `independence.json` and
`wallet-clusters.csv` are both absent, consensus counts stay distinct-wallet
counts. Build the store offline, then the boards pick it up.

```
python3 independence.py --trades trades.jsonl --clusters wallet-clusters.csv --dry-run
python3 independence.py --trades trades.jsonl --write independence.json
python3 check.py --independence-dry-run
python3 bigboard.py --independence-dry-run
python3 macro.py --independence-dry-run
python3 catalyst.py --independence-dry-run
```

`--independence-dry-run` stamps rows and prints which wallets were flagged
and who they mirror, without changing consensus counts. `NL_INDEPENDENCE=0`
disables collapsing even when a store is present.

When the filter is applied, rows also carry `consensus_raw` / `xg_sharps_raw`
so a post-mortem can see the uncollapsed count.

## Thresholds

Override with flags on `independence.py` or `NL_INDEP_*` environment
variables: `LAG_S`, `SIMULTANEOUS_S`, `MIN_SHARED`, `MIN_FOLLOW_RATE`,
`MIN_ASYMMETRY`, `MIN_FOLLOW_EVENTS`.

`independence.json` and `wallet-clusters.csv` are keyed on wallet addresses
and stay local, same footing as `signals.jsonl`.
