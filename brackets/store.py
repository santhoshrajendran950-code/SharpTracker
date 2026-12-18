"""Accounts, sessions and saved brackets (SQLite, outside the repo)."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager

ITER = 600_000
SESSION_DAYS = 30
MAX_BRACKETS = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  salt BLOB NOT NULL, hash BLOB NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY, user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS brackets(
  id TEXT PRIMARY KEY, user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL, event TEXT NOT NULL, body TEXT NOT NULL, prob REAL,
  shared INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL);
CREATE INDEX IF NOT EXISTS by_user ON brackets(user, updated);
"""


class Problem(Exception):
    """Something the user can fix; the message is shown as is."""

    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, ITER)


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, path):
        self.path = str(path)
        with self.db() as c:
            c.executescript(SCHEMA)
        os.chmod(self.path, 0o600)

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            with c:
                yield c
        finally:
            c.close()

    # ---- accounts ----
    def signup(self, name, pw):
        name = str(name or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,24}", name):
            raise Problem("Pick a username of 3 to 24 letters, numbers, dots, dashes or underscores.")
        if not isinstance(pw, str) or not 8 <= len(pw) <= 200:
            raise Problem("Use a password of at least 8 characters.")
        salt = secrets.token_bytes(16)
        h = _hash(pw, salt)
        try:
            with self.db() as c:
                uid = c.execute("INSERT INTO users(name,salt,hash,created) VALUES(?,?,?,?)",
                                (name, salt, h, time.time())).lastrowid
        except sqlite3.IntegrityError:
            raise Problem("That username is taken.", 409)
        return self._session(uid)

    def login(self, name, pw):
        with self.db() as c:
            u = c.execute("SELECT * FROM users WHERE name=?", (str(name or "").strip(),)).fetchone()
        # hash either way, so timing doesn't reveal which usernames exist
        h = _hash(str(pw or "")[:200], u["salt"] if u else b"\0" * 16)
        if not u or not hmac.compare_digest(h, u["hash"]):
            raise Problem("That username and password don't match.", 401)
        return self._session(u["id"])

    def _session(self, uid):
        token = secrets.token_urlsafe(32)
        with self.db() as c:
            c.execute("DELETE FROM sessions WHERE expires<?", (time.time(),))
            c.execute("INSERT INTO sessions VALUES(?,?,?)",
                      (_token_hash(token), uid, time.time() + SESSION_DAYS * 86400))
        return token

    def user(self, token):
        if not token:
            return None
        with self.db() as c:
            return c.execute("SELECT u.id, u.name FROM sessions s JOIN users u ON u.id=s.user "
                             "WHERE s.token=? AND s.expires>?", (_token_hash(token), time.time())).fetchone()

    def logout(self, token):
        with self.db() as c:
            c.execute("DELETE FROM sessions WHERE token=?", (_token_hash(token or ""),))

    # ---- brackets ----
    @staticmethod
    def _out(r, body=True):
        d = {k: r[k] for k in ("id", "name", "event", "prob", "created", "updated")}
        d["shared"] = bool(r["shared"])
        if body:
            d["body"] = json.loads(r["body"])
        return d

    def brackets(self, uid):
        with self.db() as c:
            return [self._out(r, body=False) for r in
                    c.execute("SELECT * FROM brackets WHERE user=? ORDER BY updated DESC", (uid,))]

    def save(self, uid, name, event, body, prob, bid=None):
        name = " ".join(str(name or "").split())[:60] or "Untitled bracket"
        now, blob = time.time(), json.dumps(body)
        with self.db() as c:
            if bid:
                n = c.execute("UPDATE brackets SET name=?, event=?, body=?, prob=?, updated=? "
                              "WHERE id=? AND user=?", (name, event, blob, prob, now, bid, uid)).rowcount
                if not n:
                    raise Problem("That bracket doesn't exist any more.", 404)
            else:
                if c.execute("SELECT count(*) FROM brackets WHERE user=?", (uid,)).fetchone()[0] >= MAX_BRACKETS:
                    raise Problem(f"You have {MAX_BRACKETS} saved brackets. Delete one to save another.")
                bid = secrets.token_urlsafe(12)
                c.execute("INSERT INTO brackets VALUES(?,?,?,?,?,?,0,?,?)",
                          (bid, uid, name, event, blob, prob, now, now))
        return self.bracket(bid, uid)

    def bracket(self, bid, uid):
        """The owner's bracket, or anyone's once it is shared."""
        with self.db() as c:
            r = c.execute("SELECT b.*, u.name AS owner FROM brackets b JOIN users u ON u.id=b.user "
                          "WHERE b.id=? AND (b.user=? OR b.shared=1)", (bid, uid or -1)).fetchone()
        if not r:
            raise Problem("No bracket at that link. It may be private or deleted.", 404)
        return dict(self._out(r), owner=r["owner"], mine=r["user"] == uid)

    def share(self, bid, uid, on):
        with self.db() as c:
            if not c.execute("UPDATE brackets SET shared=? WHERE id=? AND user=?",
                             (int(bool(on)), bid, uid)).rowcount:
                raise Problem("That bracket doesn't exist any more.", 404)

    def delete(self, bid, uid):
        with self.db() as c:
            if not c.execute("DELETE FROM brackets WHERE id=? AND user=?", (bid, uid)).rowcount:
                raise Problem("That bracket doesn't exist any more.", 404)
