#!/usr/bin/env python3
"""
Bracket builder: pick a bracket, price it from futures and moneylines.

    python3 brackets/server.py            http://localhost:8787
    PORT=9000 python3 brackets/server.py

Data lives in ~/.bracket-app (BRACKETS_HOME). Listens on this machine only;
read "Putting it online" in README.md before changing HOST.
"""
import json
import os
import re
import sys
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).parent))
import engine as E
import feeds
from store import SESSION_DAYS, Problem, Store
from tournaments import BY_ID, EVENTS

STATIC = Path(__file__).parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css")}
SIZES = (4, 8, 16, 32, 64, 128)
MAX_BODY = 64 * 1024
SECURE = os.environ.get("BRACKETS_SECURE") == "1"
TRIES, WINDOW = 10, 900


class Limiter:
    """Counts failed logins per address and per username."""

    def __init__(self):
        self.hits, self.lock = {}, threading.Lock()

    def check(self, *keys):
        now = time.time()
        with self.lock:
            self.hits = {k: [t for t in v if now - t < WINDOW] for k, v in self.hits.items()}
            if any(len(self.hits.get(k, ())) >= TRIES for k in keys):
                raise Problem("Too many attempts. Try again in 15 minutes.", 429)

    def fail(self, *keys):
        with self.lock:
            for k in keys:
                self.hits.setdefault(k, []).append(time.time())


# ---- pricing requests ------------------------------------------------------
def snap_for(eid):
    if eid not in BY_ID:
        raise Problem("No such tournament.", 404)
    s = feeds.snapshot(eid)
    if not s:
        raise Problem("Market prices aren't loading right now. Try again in a minute.", 503)
    return s


def clean(body):
    """Validate a bracket from the browser -> (snapshot, layout, spec, lines, names)."""
    if not isinstance(body, dict):
        raise Problem("That isn't a bracket.")
    s = snap_for(body.get("event"))
    size = body.get("size")
    if size is None and s["size"] is None and s["layout"]:
        layout = s["layout"]
    else:
        size = size or s["size"]
        if size not in SIZES:
            raise Problem("Choose a bracket size of 4, 8, 16, 32, 64 or 128.")
        layout = s["layout"] if size == s["size"] else E.custom_layout(size, s["best_of"])
    field = body.get("field")
    if not isinstance(field, list) or len(field) != layout.n:
        raise Problem("The field doesn't fit this bracket.")
    out, names = [], {}
    for i, t in enumerate(field):
        if layout.slots[i] is None or t in (None, ""):
            out.append(None)
            continue
        if not isinstance(t, str) or len(t) > 60:
            raise Problem("Team names can be up to 60 characters.")
        if t not in s["teams"]:         # typed in by hand
            t = " ".join(t.split())
            key = feeds.tid(t)
            if key in s["teams"]:
                t = key
            else:
                names[t] = t
        if t and t in out:
            raise Problem(f"{s['teams'].get(t, {}).get('name', t)} is in the bracket twice.")
        out.append(t or None)
    lines = {}
    raw = body.get("lines") or []
    if not isinstance(raw, list) or len(raw) > 200:
        raise Problem("Too many custom lines.")
    for x in raw:
        try:
            a, b, odds = x
            assert isinstance(a, str) and isinstance(b, str) and a != b
            p = E.from_american(odds)
        except (ValueError, TypeError, AssertionError):
            raise Problem("Enter American odds, like -150 or +130.")
        lines[(a, b) if a < b else (b, a)] = p if a < b else 1 - p
    picks = body.get("picks") or []
    if not isinstance(picks, list):
        raise Problem("That isn't a bracket.")
    return s, layout, {"event": s["id"], "size": size, "field": out,
                       "lines": raw, "picks": picks}, lines, names


def price(body, mode=None):
    s, layout, spec, lines, names = clean(body)
    P = E.Pricer(layout, spec["field"], s["strength"], s["home"], s["ml"], s["results"],
                 lines, s["default"])
    if mode:
        if mode not in ("favorites", "odds"):
            raise Problem("Unknown autofill.")
        spec["picks"] = P.autofill(spec["picks"], mode)
    out = P.price(spec["picks"])
    # store only picks that survived
    spec["picks"] = [[None if g.get("bye") else g["pick"] for g in row] for row in out["games"]]
    champ = out["champion"]
    out.update(spec=spec, layout=layout.describe(), names=names, at=s["at"],
               full=all(t or layout.slots[i] is None for i, t in enumerate(spec["field"])),
               champion_odds=out["reach"][champ][-1] if champ else None,
               champion_market=(s["teams"].get(champ) or {}).get("title") if champ else None)
    return out


def event_out(s):
    return {k: s[k] for k in ("id", "name", "at", "teams", "size", "field", "field_note", "notes",
                              "sources", "estimated", "available")}


def catalog():
    out = []
    for e in EVENTS:
        s = feeds._snaps.get(e["id"])
        out.append({"id": e["id"], "name": e["name"], "window": e["window"],
                    "available": s["available"] if s else None})
    return out


# ---- http ------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "brackets", ""
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, fmt, *args):
        if len(args) > 1 and str(args[1])[:1] in "45":
            super().log_message(fmt, *args)

    def send(self, status, body, ctype="application/json", cookie=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store" if ctype == "application/json" else "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if cookie is not None:
            age = SESSION_DAYS * 86400 if cookie else 0
            self.send_header("Set-Cookie", f"sid={cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age={age}"
                             + ("; Secure" if SECURE else ""))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def token(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", ""))
            return c["sid"].value if "sid" in c else None
        except Exception:
            return None

    def me(self, required=True):
        u = self.server.store.user(self.token())
        if not u and required:
            raise Problem("Log in to save brackets.", 401)
        return u

    def body(self):
        # JSON only, same origin only: a page elsewhere can't post with our cookie
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            raise Problem("Send JSON.", 415)
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).netloc != self.headers.get("Host"):
            raise Problem("Wrong origin.", 403)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            self.close_connection = True
            raise Problem("That's too large.", 413)
        try:
            d = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise Problem("Send JSON.")
        if not isinstance(d, dict):
            raise Problem("Send a JSON object.")
        return d

    def run(self):
        path = urlsplit(self.path).path
        try:
            if self.command in ("GET", "HEAD"):
                return self.get(path)
            return self.change(path, self.body())
        except Problem as x:
            self.close_connection = True    # the body may be unread
            self.send(x.status, {"error": str(x)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except Exception as x:
            print(f"{self.command} {path}: {type(x).__name__}: {x}", file=sys.stderr, flush=True)
            self.close_connection = True
            self.send(500, {"error": "Something broke on our side. Try again."})

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = run

    def get(self, path):
        st = self.server.store
        if path in FILES or re.fullmatch(r"/b/[\w-]{16}", path):
            f, ctype = FILES.get(path, FILES["/"])
            return self.send(200, (STATIC / f).read_bytes(), ctype)
        if path == "/api/start":
            u = self.me(False)
            return self.send(200, {"user": u["name"] if u else None, "events": catalog(),
                                   "brackets": st.brackets(u["id"]) if u else []})
        m = re.fullmatch(r"/api/events/([\w-]+)", path)
        if m:
            return self.send(200, event_out(snap_for(m[1])))
        m = re.fullmatch(r"/api/brackets/([\w-]{16})", path)
        if m:
            u = self.me(False)
            return self.send(200, st.bracket(m[1], u["id"] if u else None))
        raise Problem("Nothing here.", 404)

    def change(self, path, d):
        st, route = self.server.store, (self.command, path)
        if route == ("POST", "/api/price"):
            return self.send(200, price(d))
        if route == ("POST", "/api/autofill"):
            return self.send(200, price(d, d.get("mode") or "favorites"))
        if route in (("POST", "/api/login"), ("POST", "/api/signup")):
            lim, keys = self.server.limiter, ("ip:" + self.client_address[0],
                                              "user:" + str(d.get("name"))[:40].lower())
            lim.check(*keys)
            try:
                tok = (st.login if path.endswith("login") else st.signup)(d.get("name"), d.get("password"))
            except Problem as x:
                if x.status in (401, 409):
                    lim.fail(*keys)
                raise
            return self.send(200, {"user": st.user(tok)["name"]}, cookie=tok)
        if route == ("POST", "/api/logout"):
            st.logout(self.token())
            return self.send(200, {}, cookie="")
        u = self.me()
        if route == ("POST", "/api/brackets"):
            return self.save(u, d)
        m = re.fullmatch(r"/api/brackets/([\w-]{16})(/share)?", path)
        if m and self.command == "PUT":
            if m[2]:
                st.share(m[1], u["id"], d.get("on"))
                return self.send(200, {"shared": bool(d.get("on"))})
            return self.save(u, d, m[1])
        if m and self.command == "DELETE" and not m[2]:
            st.delete(m[1], u["id"])
            return self.send(200, {})
        raise Problem("Nothing here.", 404)

    def save(self, u, d, bid=None):
        p = price(d)
        done = p["picked"] == p["total"]
        self.send(200, self.server.store.save(u["id"], d.get("name"), p["spec"]["event"], p["spec"],
                                              p["prob"] if done else None, bid))


def make(host="127.0.0.1", port=8787, home=None):
    home = Path(home or feeds.HOME)
    home.mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.store, srv.limiter = Store(home / "brackets.db"), Limiter()
    return srv


def warm():
    for e in EVENTS:
        feeds.snapshot(e["id"])


if __name__ == "__main__":
    srv = make(os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", 8787)))
    threading.Thread(target=warm, daemon=True).start()
    print(f"Brackets on http://localhost:{srv.server_port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
