"""The local web server and its small JSON API."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import socket
import threading
import time
from datetime import date, datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from . import daily, db, feeds, messages, scoring, themes

WEB = (db.ROOT / "web").resolve()
# Spelled out, because Windows takes its list from the registry, where .js is sometimes plain text.
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml", ".ttf": "font/ttf", ".txt": "text/plain; charset=utf-8"}
LOGIN = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><title>Planner</title>
<style>body{font:17px system-ui;background:#1b1420;color:#f4ead2;display:grid;place-items:center;min-height:100vh;margin:0}
input,button{font:inherit;padding:12px;border-radius:5px;border:0;margin:6px 0;display:block;width:260px;box-sizing:border-box}
button{background:#d8a63c;color:#20140a}</style><form method=post action=/login><label>Planner password
<input type=password name=password autofocus autocomplete=current-password></label><button>Open planner</button>%s</form>"""


def project_repo():
    """The public repository address from project.json, or an empty string."""
    try:
        repo = str(json.loads((db.ROOT / "project.json").read_text(encoding="utf-8")).get("repo", ""))
    except (OSError, ValueError, AttributeError):
        return ""
    return repo.rstrip("/") if repo.startswith("https://github.com/") else ""


def state(con):
    data, now = db.load(con), datetime.now()
    today, s = now.date(), data["settings"]
    scores, feed, fest = scoring.compute(data, today), feeds.public(), daily.festival(s, today)
    return {**data, **feed, "festivals": daily.festivals(), "festival": fest and fest["id"],
            "daily": {**daily.quote(s, today), "line": daily.line(data, scores, today, feed["events"])}, "scores": scores, "today": now.date().isoformat(), "now": time.time(),
            "streak": scoring.streak(data, now.date()), "smtp": messages.smtp_public(),
            "nudges": scoring.nudges(data, scores, now.date(), now.hour), "themes": themes.all_themes(),
            "repo": project_repo()}


class Handler(BaseHTTPRequestHandler):
    password = None        # set when the planner is reachable from other computers
    secret = secrets.token_bytes(32)
    login_lock = threading.Lock()
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *a):
        pass

    # ---------- plumbing ----------
    def reply(self, code, body, ctype="application/json; charset=utf-8", headers=()):
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        for k, v in [("Content-Type", ctype), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                     ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                     ("Referrer-Policy", "no-referrer"),
                     ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                 "img-src 'self' data:"), *headers]:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def token(self):
        return hmac.new(self.secret, self.password.encode(), hashlib.sha256).hexdigest()

    def allowed(self):
        if self.password is None:
            # Only answer to local names, so a website can't reach in through DNS tricks.
            host = urlsplit("//" + self.headers.get("Host", "")).hostname
            if host not in ("localhost", "127.0.0.1", "::1"):
                self.reply(403, {"error": "This planner only answers on localhost."})
                return False
            return True
        jar = SimpleCookie(self.headers.get("Cookie", ""))
        if "planner" in jar and hmac.compare_digest(jar["planner"].value.encode(), self.token().encode()):
            return True
        if self.path.startswith("/api/"):
            self.reply(401, {"error": "Signed out. Reload the page to sign in again."})
        else:
            self.reply(200, LOGIN % "", "text/html; charset=utf-8")
        return False

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 50_000_000:
            self.close_connection = True
            raise db.Bad("That's too large.")
        return self.rfile.read(n)

    # ---------- routes ----------
    def do_GET(self):
        if not self.allowed():
            return
        path = urlsplit(self.path).path
        if path == "/api/state":
            with db.connect() as con:
                return self.reply(200, state(con))
        if path in ("/api/export", "/api/calendar.ics"):
            with db.connect() as con:
                if path.endswith("ics"):
                    body, name, kind = messages.calendar(db.load(con)), "planner.ics", "text/calendar; charset=utf-8"
                else:
                    body, kind = json.dumps({**db.export(con), "themes": themes.custom()}, indent=1), "application/json"
                    name = "planner-backup-%s.json" % date.today().isoformat()
            return self.reply(200, body, kind, [("Content-Disposition", 'attachment; filename="%s"' % name)])
        if path.startswith("/api/board/") and path[11:].isdigit():
            with db.connect() as con:
                r = con.execute("SELECT jpeg FROM board WHERE id=?", (int(path[11:]),)).fetchone()
            return self.reply(200, base64.b64decode(r["jpeg"]), "image/jpeg") if r else self.reply(404, {"error": "Not found"})
        f = (WEB / (path.lstrip("/") or "index.html")).resolve()
        if WEB not in f.parents or not f.is_file():
            return self.reply(404, {"error": "Not found"})
        self.reply(200, f.read_bytes(), TYPES.get(f.suffix.lower(), "application/octet-stream"))

    do_HEAD = do_GET

    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            raw = self.body()
            if path == "/login" and self.password is not None:
                return self.login(raw)
            if not self.allowed():
                return
            # Browsers can't send this type across sites without permission, which blocks forged requests.
            if not self.headers.get("Content-Type", "").startswith("application/json"):
                return self.reply(415, {"error": "Send JSON."})
            try:
                data = json.loads(raw or b"{}")
            except ValueError:
                raise db.Bad("That isn't valid JSON.")
            if not isinstance(data, dict):
                raise db.Bad("Send a JSON object.")
            try:
                extra = self.act(path, data) or {}
            except (KeyError, TypeError, ValueError, AttributeError, OverflowError, db.sqlite3.IntegrityError) as err:
                raise db.Bad("Something in that request was missing or invalid. (%s)" % err)
            with db.connect() as con:
                self.reply(200, {**state(con), **extra})
        except db.Bad as err:
            self.reply(400, {"error": str(err)})
        except (ConnectionError, TimeoutError):
            raise
        except Exception as err:  # say so, rather than hanging up and looking switched off
            print("  Request to %s failed: %r" % (path, err), flush=True)
            self.reply(500, {"error": "Something went wrong in the planner. The window it runs in has the details."})

    def login(self, raw):
        from urllib.parse import parse_qs
        given = parse_qs(raw.decode("utf-8", "replace")).get("password", [""])[0]
        with self.login_lock:  # one attempt at a time, and wrong ones are slow
            ok = hmac.compare_digest(given.encode(), self.password.encode())
            if not ok:
                time.sleep(1)
        if not ok:
            return self.reply(200, LOGIN % "<p>That password didn't match.</p>", "text/html; charset=utf-8")
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        self.reply(303, "", "text/plain", [("Location", "/"), (
            "Set-Cookie", "planner=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000%s" % (self.token(), secure))])

    def act(self, path, x):
        parts = path.strip("/").split("/")[1:]
        what, verb = parts[0] if parts else "", parts[1] if len(parts) > 1 else ""
        if what == "test-email":
            with db.connect() as con:
                data = db.load(con)
            theme = daily.look(data["settings"], date.today())
            html = messages.layout(theme, theme["words"]["nudge"],
                                   [messages.para("Your planner can reach you here.")], self.origin())
            messages.send_email(data["settings"]["email_to"], "Your planner is connected",
                                "Your planner can reach you here.", html)
            return
        if what == "test-desktop":
            if not messages.desktop("Your planner is connected", "Reminders will look like this."):
                raise db.Bad("This computer can't show notifications from the planner.")
            return
        if what == "calendar":  # these three use the network, so the database isn't held open
            return feeds.disconnect() if x.get("disconnect") else feeds.connect(x["urls"])
        if what == "refresh":
            return feeds.refresh_calendar()
        if what == "place":
            place = feeds.find_place(x["name"]) if x.get("name") else None
            with db.connect() as con:
                db.put_settings(con, {"place": place})
            return feeds.refresh_weather(place)
        with db.connect() as con:
            if what in db.SAVERS and verb in ("save", "remove", "restore", "move"):
                rid = int(x["id"]) if x.get("id") else None
                if verb == "save":
                    return {"saved": db.SAVERS[what](con, x, rid)}
                if verb == "move":
                    return db.move(con, what, rid, x["step"])
                return (db.remove if verb == "remove" else db.restore)(con, what, rid)
            if what == "log":
                return db.log(con, int(x["activity_id"]), x["date"], x.get("value"))
            if what == "journal":
                return db.save_journal(con, x["date"], x)
            if what == "gentle":
                return db.gentle(con, x["date"], x.get("on"))
            if what in ("focus", "review", "year_page", "board"):
                return getattr(db, what)(con, x)
            if what == "settings":
                return db.put_settings(con, x)
            if what == "timer":
                note = db.timer_action(con, x.get("action"), x.get("activity_id"), x.get("minutes"), x.get("date"))
                return {"note": note} if note else None
            if what == "smtp":
                return messages.save_smtp(x)
            if what == "import":
                db.restore_backup(con, x)
                return themes.restore(x.get("themes"))
            if what == "themes":
                if verb == "remove":
                    return themes.delete(x.get("id"))
                slug = themes.save(x)
                return db.put_settings(con, {"theme": slug})
        raise db.Bad("Unknown request.")

    def origin(self):
        proto = "https" if self.headers.get("X-Forwarded-Proto") == "https" else "http"
        return "%s://%s" % (proto, self.headers.get("Host", "localhost"))


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows "reuse" would let a second planner share the port instead of finding the first one.
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(host, port, password):
    Handler.password = password
    return Server((host, port), Handler)
