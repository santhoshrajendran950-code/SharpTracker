"""Local store for category collectors.

Wallet-level files stay under ~/nl-research/<store>/ (EXP-038: midterms).
The repo only ever receives wallet-free aggregates.
"""
from __future__ import print_function

import json
import os
import tempfile

HOME = os.path.expanduser("~")
DEFAULT_ROOT = os.path.join(HOME, "nl-research")
REPO = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))


def research_root():
    return os.environ.get("NL_RESEARCH") or DEFAULT_ROOT


def store_dir(name, root=None):
    path = os.path.join(root or research_root(), name)
    return path


def ensure_dir(path):
    os.makedirs(path, exist_ok=True)
    return path


def assert_not_in_repo(path):
    real = os.path.realpath(path)
    repo = os.path.realpath(REPO)
    if real == repo or real.startswith(repo + os.sep):
        # Allow results/ wallet-free markdown; refuse json/jsonl with wallets.
        rel = os.path.relpath(real, repo)
        if rel.startswith("results" + os.sep) and real.endswith(".md"):
            return
        raise RuntimeError(
            "refusing to write wallet-level data inside the repo: %s "
            "(EXP-038 / docs/exclusions.md)" % path)


def write_json(path, obj, wallet_level=True):
    if wallet_level:
        assert_not_in_repo(path)
    ensure_dir(os.path.dirname(path) or ".")
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(obj, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_jsonl(path, rows, wallet_level=True):
    if wallet_level:
        assert_not_in_repo(path)
    ensure_dir(os.path.dirname(path) or ".")
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "w") as fh:
            for row in rows:
                fh.write(json.dumps(row, sort_keys=True) + "\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def append_jsonl(path, row, wallet_level=True):
    if wallet_level:
        assert_not_in_repo(path)
    ensure_dir(os.path.dirname(path) or ".")
    with open(path, "a") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")


def read_json(path, default=None):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def read_jsonl(path):
    rows = []
    try:
        with open(path) as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        return []
    return rows


def done_keys(path, key):
    return {r.get(key) for r in read_jsonl(path) if r.get(key)}
