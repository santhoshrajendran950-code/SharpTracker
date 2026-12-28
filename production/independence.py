#!/usr/bin/env python3
"""
Copycat and linked-wallet filter for ensemble consensus.

    python3 independence.py --trades trades.jsonl
    python3 independence.py --trades trades.jsonl --clusters wallet-clusters.csv --dry-run
    python3 independence.py --trades trades.jsonl --write independence.json
    python3 independence.py --report independence.json

Why this exists. `check.mark_consensus`, EXP-034 (`mark_xgate`), and the
non-sports boards (`macro.py`, `catalyst.py`) count distinct wallets. A
copycat cascade or a same-owner multi-wallet cluster therefore looks like
several independent sharps. This module collapses those linked wallets to
one vote.

Detection is behavioral and directional:

  * A follow is the same market AND the same outcome, with the follower's
    first buy landing after the leader's and inside LAG_S.
  * Entries within SIMULTANEOUS_S of each other are treated as independent
    arrivals, not a follow. Two sharps who happen to buy the same side at
    the same time stay two votes.
  * A wallet is a copycat of a lead only when the follow pattern repeats
    across MIN_SHARED markets, the follow rate is high, AND the timing is
    asymmetric: the lead rarely follows the other wallet. Both wallets are
    never discarded. The leader keeps the vote; the follower is collapsed
    into the leader's cluster.

External labels (Dune / Arkham / a CSV of wallet,cluster_id) union with the
behavioral links. One cluster is one independent vote.

Live sports scans do not fetch extra trade history. If `independence.json`
or `wallet-clusters.csv` is absent, consensus counting is unchanged. Build
the store offline from a trades JSONL, then the boards pick it up.

Thresholds (override with NL_INDEP_* env vars):

    LAG_S              900     follow window, seconds
    SIMULTANEOUS_S     5       |dt| at or under this is simultaneous
    MIN_SHARED         3       shared market/outcome entries required
    MIN_FOLLOW_RATE    0.70    follower entered after the lead this often
    MIN_ASYMMETRY      0.40    follow_rate(B of A) - follow_rate(A of B)
    MIN_FOLLOW_EVENTS  3       absolute follows required

PRIVACY. independence.json and wallet-clusters.csv are keyed on wallet
addresses. Same footing as signals.jsonl: local only, never synced.
"""
from __future__ import print_function

import csv
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))

LAG_S = float(os.environ.get("NL_INDEP_LAG_S", "900"))
SIMULTANEOUS_S = float(os.environ.get("NL_INDEP_SIMULTANEOUS_S", "5"))
MIN_SHARED = int(os.environ.get("NL_INDEP_MIN_SHARED", "3"))
MIN_FOLLOW_RATE = float(os.environ.get("NL_INDEP_MIN_FOLLOW_RATE", "0.70"))
MIN_ASYMMETRY = float(os.environ.get("NL_INDEP_MIN_ASYMMETRY", "0.40"))
MIN_FOLLOW_EVENTS = int(os.environ.get("NL_INDEP_MIN_FOLLOW_EVENTS", "3"))
STORE = os.environ.get("NL_INDEP_STORE", "independence.json")
CLUSTERS = os.environ.get("NL_INDEP_CLUSTERS", "wallet-clusters.csv")


def config(**overrides):
    """Resolved thresholds. Keyword overrides win over env / defaults."""
    cfg = {
        "lag_s": LAG_S,
        "simultaneous_s": SIMULTANEOUS_S,
        "min_shared": MIN_SHARED,
        "min_follow_rate": MIN_FOLLOW_RATE,
        "min_asymmetry": MIN_ASYMMETRY,
        "min_follow_events": MIN_FOLLOW_EVENTS,
    }
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    return cfg


def _norm_wallet(w):
    return (w or "").strip().lower()


def _ts(v):
    if v is None or v == "":
        return None
    try:
        t = float(v)
    except (TypeError, ValueError):
        return None
    # millisecond timestamps from some exports
    if t > 1e12:
        t /= 1000.0
    return t


def trade_key(row):
    """(market, outcome) a copycat would have to mirror. None if incomplete."""
    market = (row.get("market") or row.get("conditionId") or row.get("cond")
              or row.get("slug") or "")
    raw_side = str(row.get("side") or "").strip()
    # Activity rows use side=BUY/SELL and put the outcome in `outcome`.
    # Position / signal rows use side as the outcome name.
    if raw_side.upper() in ("BUY", "SELL", "B", "S"):
        outcome = row.get("outcome") or row.get("asset") or ""
    else:
        outcome = row.get("outcome") or raw_side or row.get("asset") or ""
    market, outcome = str(market).strip(), str(outcome).strip().lower()
    if not market or not outcome:
        return None
    return market, outcome


def is_entry(row):
    """True when the row is a buy that opens or adds to a position."""
    typ = str(row.get("type") or row.get("activity") or "TRADE").upper()
    if typ and typ not in ("TRADE", "BUY", ""):
        return False
    side = str(row.get("trade_side") or row.get("action") or row.get("side_trade")
               or "").upper()
    raw_side = str(row.get("side") or "").upper()
    if side in ("SELL", "S") or raw_side in ("SELL", "S"):
        return False
    return True


def first_entries(trades):
    """wallet -> {(market, outcome): first_ts}.

    Later buys on the same outcome do not move the clock: copycats mirror
    the decision to enter, not every add.
    """
    first = defaultdict(dict)
    for row in trades:
        if not is_entry(row):
            continue
        w = _norm_wallet(row.get("wallet") or row.get("user") or row.get("proxyWallet"))
        key = trade_key(row)
        ts = _ts(row.get("ts") or row.get("timestamp") or row.get("t") or row.get("t_ts"))
        if not w or key is None or ts is None:
            continue
        prev = first[w].get(key)
        if prev is None or ts < prev:
            first[w][key] = ts
    return first


class UnionFind(object):
    def __init__(self):
        self.parent = {}

    def add(self, x):
        if x not in self.parent:
            self.parent[x] = x

    def find(self, x):
        self.add(x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        # stable: smaller id is the root until representatives are chosen
        if rb < ra:
            ra, rb = rb, ra
        self.parent[rb] = ra


def _pair_timing(entries_a, entries_b, lag_s, simultaneous_s):
    """Compare two wallets' first entries on shared market/outcomes.

    Returns dict with shared, follow_ab (B followed A), follow_ba, simultaneous,
    lags_ab, lags_ba.
    """
    shared = set(entries_a) & set(entries_b)
    follow_ab = follow_ba = simul = 0
    lags_ab, lags_ba = [], []
    for key in shared:
        dt = entries_b[key] - entries_a[key]
        adt = abs(dt)
        if adt <= simultaneous_s:
            simul += 1
        elif 0 < dt <= lag_s:
            follow_ab += 1
            lags_ab.append(dt)
        elif 0 < -dt <= lag_s:
            follow_ba += 1
            lags_ba.append(-dt)
    return {
        "shared": len(shared),
        "follow_ab": follow_ab,
        "follow_ba": follow_ba,
        "simultaneous": simul,
        "lags_ab": lags_ab,
        "lags_ba": lags_ba,
    }


def detect_copycats(trades, cfg=None):
    """Directed copycat links from trade history.

    Each link is follower -> leader, with the evidence that produced it.
    A pair that is simultaneous, late, or symmetric is left unlinked.
    """
    cfg = cfg or config()
    first = first_entries(trades)
    wallets = sorted(first)
    links = []
    for i, a in enumerate(wallets):
        for b in wallets[i + 1:]:
            stats = _pair_timing(first[a], first[b], cfg["lag_s"], cfg["simultaneous_s"])
            n = stats["shared"]
            if n < cfg["min_shared"]:
                continue
            rate_ab = stats["follow_ab"] / float(n)   # B followed A
            rate_ba = stats["follow_ba"] / float(n)   # A followed B
            # B copies A
            if (stats["follow_ab"] >= cfg["min_follow_events"]
                    and rate_ab >= cfg["min_follow_rate"]
                    and (rate_ab - rate_ba) >= cfg["min_asymmetry"]):
                links.append(_link(b, a, stats, stats["follow_ab"], stats["follow_ba"],
                                   rate_ab, rate_ba, stats["lags_ab"]))
            # A copies B
            elif (stats["follow_ba"] >= cfg["min_follow_events"]
                    and rate_ba >= cfg["min_follow_rate"]
                    and (rate_ba - rate_ab) >= cfg["min_asymmetry"]):
                links.append(_link(a, b, stats, stats["follow_ba"], stats["follow_ab"],
                                   rate_ba, rate_ab, stats["lags_ba"]))
    return links


def _median(xs):
    if not xs:
        return None
    ys = sorted(xs)
    m = len(ys) // 2
    if len(ys) % 2:
        return ys[m]
    return 0.5 * (ys[m - 1] + ys[m])


def _link(follower, leader, stats, follows, reverse_follows, follow_rate, reverse_rate, lags):
    return {
        "follower": follower,
        "leader": leader,
        "shared": stats["shared"],
        "follows": follows,
        "reverse_follows": reverse_follows,
        "simultaneous": stats["simultaneous"],
        "follow_rate": round(follow_rate, 4),
        "reverse_rate": round(reverse_rate, 4),
        "median_lag_s": _median(lags),
        "kind": "copycat",
    }


def load_cluster_labels(path):
    """wallet -> {cluster, source} from CSV or JSON. Missing file -> {}."""
    if not path or not os.path.exists(path):
        return {}
    labels = {}
    if path.endswith(".json"):
        with open(path) as f:
            data = json.load(f)
        if isinstance(data, dict):
            # {wallet: cluster} or {wallet: {cluster, source}}
            for w, v in data.items():
                if isinstance(v, dict):
                    cid = v.get("cluster") or v.get("cluster_id") or v.get("id")
                    src = v.get("source") or "json"
                else:
                    cid, src = v, "json"
                if cid:
                    labels[_norm_wallet(w)] = {"cluster": str(cid), "source": src}
        elif isinstance(data, list):
            for row in data:
                w = _norm_wallet(row.get("wallet") or row.get("address"))
                cid = row.get("cluster") or row.get("cluster_id") or row.get("owner")
                if w and cid:
                    labels[w] = {"cluster": str(cid),
                                 "source": row.get("source") or "json"}
        return labels
    with open(path, newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(f, dialect=dialect)
        if not reader.fieldnames:
            return {}
        fields = {h.lower().strip(): h for h in reader.fieldnames}
        wcol = (fields.get("wallet") or fields.get("address")
                or fields.get("proxywallet") or reader.fieldnames[0])
        ccol = (fields.get("cluster_id") or fields.get("cluster")
                or fields.get("owner") or fields.get("entity")
                or (reader.fieldnames[1] if len(reader.fieldnames) > 1 else None))
        scol = fields.get("source")
        if not ccol:
            return {}
        for row in reader:
            w = _norm_wallet(row.get(wcol))
            cid = (row.get(ccol) or "").strip()
            if w and cid:
                labels[w] = {"cluster": cid,
                             "source": (row.get(scol) if scol else None) or "csv"}
    return labels


def load_trades(path):
    """JSONL or JSON list of trade rows."""
    trades = []
    with open(path) as f:
        head = f.read(1)
        f.seek(0)
        if head == "[":
            data = json.load(f)
            return list(data) if isinstance(data, list) else []
        for line in f:
            line = line.strip()
            if not line:
                continue
            trades.append(json.loads(line))
    return trades


class IndependenceModel(object):
    """Cluster map plus the evidence that built it."""

    def __init__(self, links=None, labels=None, cfg=None):
        self.cfg = cfg or config()
        self.links = list(links or [])
        self.labels = dict(labels or {})
        self.copycat_of = {}          # follower -> leader (direct)
        self.uf = UnionFind()
        self._build()

    def _build(self):
        for link in self.links:
            f, lead = _norm_wallet(link["follower"]), _norm_wallet(link["leader"])
            self.uf.union(f, lead)
            # keep the first / strongest leader if a follower is claimed twice
            prev = self.copycat_of.get(f)
            if prev is None or link.get("follow_rate", 0) >= prev.get("follow_rate", 0):
                self.copycat_of[f] = link
        by_label = defaultdict(list)
        for w, info in self.labels.items():
            w = _norm_wallet(w)
            self.uf.add(w)
            by_label[info["cluster"]].append(w)
        for members in by_label.values():
            for other in members[1:]:
                self.uf.union(members[0], other)
        self.members = defaultdict(set)
        for w in list(self.uf.parent):
            self.members[self.uf.find(w)].add(w)
        self.representative_of = {}
        for root, members in self.members.items():
            rep = self._pick_representative(members)
            for w in members:
                self.representative_of[w] = rep

    def _pick_representative(self, members):
        """Leader if the cluster has one; otherwise a stable wallet id.

        A leader is a member that nobody in the cluster is recorded as
        following, and that at least one member copies. External-only
        clusters have no behavioral leader, so the lexicographically first
        wallet is the vote id — the count is what matters.
        """
        followers = {w for w in members if w in self.copycat_of
                     and _norm_wallet(self.copycat_of[w]["leader"]) in members}
        leaders = [w for w in members if w not in followers]
        if not leaders:
            leaders = list(members)
        # prefer a wallet that others copy
        def score(w):
            n = sum(1 for f, link in self.copycat_of.items()
                    if f in members and _norm_wallet(link["leader"]) == w)
            return (-n, w)
        return sorted(leaders, key=score)[0]

    def representative(self, wallet):
        w = _norm_wallet(wallet)
        if not w:
            return w
        if w not in self.uf.parent:
            return w
        return self.representative_of.get(w, w)

    def cluster_id(self, wallet):
        w = _norm_wallet(wallet)
        if w in self.labels:
            return "label:" + self.labels[w]["cluster"]
        if w in self.uf.parent:
            return "cluster:" + self.representative(w)
        return "wallet:" + w

    def independent_count(self, wallets):
        return len({self.representative(w) for w in wallets if w})

    def collapse(self, wallets):
        """Unique representatives, stable order."""
        seen, out = set(), []
        for w in wallets:
            r = self.representative(w)
            if r not in seen:
                seen.add(r)
                out.append(r)
        return out

    def stamp_row(self, row):
        w = _norm_wallet(row.get("wallet"))
        row["indep_id"] = self.representative(w) if w else w
        row["cluster_id"] = self.cluster_id(w) if w else None
        link = self.copycat_of.get(w)
        if link:
            row["copycat_of"] = _norm_wallet(link["leader"])
            row["copycat_follow_rate"] = link.get("follow_rate")
            row["copycat_median_lag_s"] = link.get("median_lag_s")
        else:
            row["copycat_of"] = None
        if w in self.labels:
            row["owner_cluster"] = self.labels[w]["cluster"]
            row["owner_source"] = self.labels[w].get("source")
        return row

    def to_store(self):
        clusters = {}
        for w, rep in sorted(self.representative_of.items()):
            clusters.setdefault(rep, []).append(w)
        return {
            "version": 1,
            "cfg": self.cfg,
            "links": self.links,
            "labels": self.labels,
            "copycat_of": {f: link["leader"] for f, link in self.copycat_of.items()},
            "clusters": clusters,
        }

    @classmethod
    def from_store(cls, data):
        labels = data.get("labels") or {}
        # store may have labels as {wallet: cluster} from older writes
        norm = {}
        for w, v in labels.items():
            if isinstance(v, dict):
                norm[_norm_wallet(w)] = v
            else:
                norm[_norm_wallet(w)] = {"cluster": str(v), "source": "store"}
        return cls(links=data.get("links") or [], labels=norm, cfg=data.get("cfg") or config())


def build_model(trades=None, labels=None, cfg=None):
    cfg = cfg or config()
    links = detect_copycats(trades or [], cfg) if trades else []
    return IndependenceModel(links=links, labels=labels or {}, cfg=cfg)


def _search_paths(name):
    if not name:
        return []
    if os.path.isabs(name):
        return [name]
    return [name, os.path.join(HERE, name),
            os.path.join(os.path.expanduser("~"), ".nightly-line", name)]


def find_file(name):
    for p in _search_paths(name):
        if p and os.path.exists(p):
            return p
    return None


def load_model(store=None, clusters=None, trades=None, cfg=None):
    """Load a live model. Returns None when nothing is on disk and no trades
    were passed — callers then keep distinct-wallet counting.
    """
    cfg = cfg or config()
    labels = {}
    cpath = find_file(clusters or CLUSTERS)
    if cpath:
        labels = load_cluster_labels(cpath)
    tpath = trades if trades and os.path.exists(trades) else None
    spath = find_file(store or STORE)
    if tpath:
        return build_model(load_trades(tpath), labels, cfg)
    if spath:
        with open(spath) as f:
            data = json.load(f)
        model = IndependenceModel.from_store(data)
        if labels:
            # CSV overrides / additions merge on top of the stored links
            merged = dict(model.labels)
            merged.update(labels)
            model = IndependenceModel(links=model.links, labels=merged, cfg=model.cfg)
        return model
    if labels:
        return IndependenceModel(links=[], labels=labels, cfg=cfg)
    return None


def apply_enabled():
    """NL_INDEPENDENCE=0 disables collapsing even when a store is present."""
    v = os.environ.get("NL_INDEPENDENCE", "1").strip().lower()
    return v not in ("0", "false", "off", "no")


def vote_id(wallet, model):
    if not model:
        return _norm_wallet(wallet) or wallet
    return model.representative(wallet)


def stamp_hits(hits, model):
    if not model:
        return hits
    for h in hits:
        model.stamp_row(h)
    return hits


def prepare_hits(hits, dry_run=False):
    """Load the live model, stamp rows, and return the model to count with.

    Returns None when there is no store, when NL_INDEPENDENCE=0, or on a
    dry run. Dry-run still stamps rows and prints the diagnostic so a board
    can be inspected without changing consensus counts. A missing store is
    a no-op: sports scans keep distinct-wallet counting.
    """
    model = load_model()
    if not model:
        return None
    stamp_hits(hits, model)
    if dry_run or not apply_enabled():
        report(model, hits)
        if dry_run:
            print("independence dry-run: consensus counts left uncollapsed")
        return None
    return model


def report(model, hits=None, file=None):
    """Human-readable diagnostic. Dry-run uses this and changes no counts."""
    out = file or sys.stdout
    links = model.links
    labeled = model.labels
    n_wallets = len(model.uf.parent)
    n_clusters = len(model.members)
    n_copy = len(model.copycat_of)
    print("INDEPENDENCE · %d wallet(s) in the map · %d cluster(s) · "
          "%d copycat link(s) · %d external label(s)"
          % (n_wallets, n_clusters, n_copy, len(labeled)), file=out)
    cfg = model.cfg
    print("  thresholds: lag %.0fs · simultaneous <= %.0fs · shared >= %d · "
          "follow rate >= %.2f · asymmetry >= %.2f · follows >= %d"
          % (cfg["lag_s"], cfg["simultaneous_s"], cfg["min_shared"],
             cfg["min_follow_rate"], cfg["min_asymmetry"], cfg["min_follow_events"]),
          file=out)
    if not links and not labeled:
        print("  no copycat links and no external clusters", file=out)
    for link in sorted(links, key=lambda r: (r["leader"], r["follower"])):
        lag = link.get("median_lag_s")
        lag_s = ("%.0fs" % lag) if lag is not None else "?"
        print("  COPYCAT  %s  mirrors  %s  shared=%d follow=%d/%d "
              "reverse=%d simultaneous=%d median_lag=%s"
              % (link["follower"], link["leader"], link["shared"],
                 link["follows"], link["shared"], link["reverse_follows"],
                 link["simultaneous"], lag_s), file=out)
    by_label = defaultdict(list)
    for w, info in labeled.items():
        by_label[(info["cluster"], info.get("source") or "csv")].append(w)
    for (cid, src), members in sorted(by_label.items()):
        print("  CLUSTER  %s (%s)  %s" % (cid, src, " ".join(sorted(members))),
              file=out)
    for rep, members in sorted(model.to_store()["clusters"].items()):
        if len(members) < 2:
            continue
        print("  VOTE     %s  <=  %s" % (rep, " ".join(sorted(members))), file=out)
    if hits:
        # show current-board collapse if rows were provided
        groups = defaultdict(list)
        for h in hits:
            key = (h.get("event") or h.get("slug") or h.get("cond"),
                   h.get("view_label") or h.get("side") or h.get("market"))
            groups[key].append(h.get("wallet"))
        collapsed = 0
        for key, ws in groups.items():
            raw, indep = len(set(ws)), model.independent_count(ws)
            if raw != indep:
                collapsed += 1
                print("  CONSENSUS  %s %s: %d wallets -> %d independent"
                      % (key[0], key[1], raw, indep), file=out)
        if not collapsed:
            print("  board consensus counts unchanged on this slate", file=out)
    return model


def write_store(model, path):
    with open(path, "w") as f:
        json.dump(model.to_store(), f, indent=2, sort_keys=True)
        f.write("\n")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--help" in argv or "-h" in argv:
        print(__doc__)
        return 0
    trades_path = argv[argv.index("--trades") + 1] if "--trades" in argv else None
    clusters_path = argv[argv.index("--clusters") + 1] if "--clusters" in argv else None
    store_path = argv[argv.index("--store") + 1] if "--store" in argv else STORE
    write_path = argv[argv.index("--write") + 1] if "--write" in argv else None
    report_path = argv[argv.index("--report") + 1] if "--report" in argv else None
    dry = "--dry-run" in argv
    cfg = config(
        lag_s=float(argv[argv.index("--lag") + 1]) if "--lag" in argv else None,
        simultaneous_s=float(argv[argv.index("--simultaneous") + 1]) if "--simultaneous" in argv else None,
        min_shared=int(argv[argv.index("--min-shared") + 1]) if "--min-shared" in argv else None,
        min_follow_rate=float(argv[argv.index("--min-follow-rate") + 1]) if "--min-follow-rate" in argv else None,
        min_asymmetry=float(argv[argv.index("--min-asymmetry") + 1]) if "--min-asymmetry" in argv else None,
        min_follow_events=int(argv[argv.index("--min-follows") + 1]) if "--min-follows" in argv else None,
    )
    if report_path:
        with open(report_path) as f:
            model = IndependenceModel.from_store(json.load(f))
        report(model)
        return 0
    labels = load_cluster_labels(clusters_path) if clusters_path else {}
    if not labels:
        cpath = find_file(CLUSTERS)
        if cpath:
            labels = load_cluster_labels(cpath)
    trades = load_trades(trades_path) if trades_path else []
    if not trades and not labels and not find_file(store_path):
        print("independence.py: pass --trades trades.jsonl and/or --clusters file "
              "(or place independence.json / wallet-clusters.csv in the live dir).",
              file=sys.stderr)
        return 2
    if trades or labels:
        model = build_model(trades, labels, cfg)
    else:
        model = load_model(store=store_path, clusters=clusters_path, cfg=cfg)
    report(model)
    if dry:
        print("dry-run: store not written, consensus counts not changed")
        return 0
    if write_path:
        write_store(model, write_path)
        print("wrote %s" % write_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
