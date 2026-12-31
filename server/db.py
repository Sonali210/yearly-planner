"""Storage. One SQLite file in data/, which git ignores."""
import base64
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from . import presets

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("PLANNER_DATA", ROOT / "data"))
LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS groups(id INTEGER PRIMARY KEY, name TEXT NOT NULL, color INTEGER NOT NULL,
  position INTEGER NOT NULL, nudge_after INTEGER NOT NULL DEFAULT 0, nudge_text TEXT NOT NULL DEFAULT '',
  archived_on TEXT);
CREATE TABLE IF NOT EXISTS activities(id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL REFERENCES groups(id),
  name TEXT NOT NULL, kind TEXT NOT NULL, target REAL NOT NULL DEFAULT 1, unit TEXT NOT NULL DEFAULT '',
  days TEXT NOT NULL, per_week INTEGER, timer_minutes INTEGER NOT NULL DEFAULT 0,
  remind_at TEXT NOT NULL DEFAULT '', hint TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL,
  started_on TEXT NOT NULL, archived_on TEXT);
CREATE TABLE IF NOT EXISTS entries(activity_id INTEGER NOT NULL REFERENCES activities(id), date TEXT NOT NULL,
  value REAL NOT NULL, target REAL NOT NULL, minutes REAL NOT NULL DEFAULT 0, PRIMARY KEY(activity_id, date));
CREATE TABLE IF NOT EXISTS journal(date TEXT PRIMARY KEY, mood INTEGER, win TEXT NOT NULL DEFAULT '',
  fun TEXT NOT NULL DEFAULT '', care TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS goals(id INTEGER PRIMARY KEY, group_id INTEGER REFERENCES groups(id),
  title TEXT NOT NULL, year INTEGER NOT NULL, month INTEGER, target REAL NOT NULL DEFAULT 1,
  unit TEXT NOT NULL DEFAULT '', activity_id INTEGER REFERENCES activities(id), progress REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS focus(id INTEGER PRIMARY KEY, date TEXT NOT NULL, text TEXT NOT NULL,
  done INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS gentle(date TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS reviews(week TEXT PRIMARY KEY, worked TEXT NOT NULL DEFAULT '',
  hard TEXT NOT NULL DEFAULT '', next TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS years(year INTEGER PRIMARY KEY, word TEXT NOT NULL DEFAULT '', why TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS board(id INTEGER PRIMARY KEY, year INTEGER NOT NULL, caption TEXT NOT NULL DEFAULT '',
  jpeg TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sent(key TEXT PRIMARY KEY, at REAL NOT NULL);
"""
# Columns added after the first release: (table, column, definition)
ADDED = [("activities", "month_day", "INTEGER"), ("activities", "icon", "TEXT NOT NULL DEFAULT ''"), ("goals", "quarter", "INTEGER"), ("goals", "why", "TEXT NOT NULL DEFAULT ''"),
         ("goals", "steps", "TEXT NOT NULL DEFAULT '[]'")]
TABLES = ["settings", "groups", "activities", "entries", "journal", "goals", "focus", "gentle", "reviews", "years",
          "board"]
KINDS = ("check", "minutes", "count", "limit", "measure")


class Bad(Exception):
    """The request was wrong; the message is shown to the person."""


@contextmanager
def connect():
    with LOCK:
        DATA.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(DATA / "planner.db"))
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        try:
            with con:
                yield con
        finally:
            con.close()


def init(theme=None, year=None, name=None):
    with connect() as con:
        con.executescript(SCHEMA)
        for table, col, kind in ADDED:
            if col not in [r["name"] for r in con.execute("PRAGMA table_info(%s)" % table)]:
                con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, col, kind))
        have = {r["key"] for r in con.execute("SELECT key FROM settings")}
        fresh = not have
        for k, v in presets.SETTINGS.items():
            if k not in have:
                con.execute("INSERT INTO settings VALUES(?,?)", (k, json.dumps(v)))
        if fresh:
            for g in presets.GROUPS:
                gid = save_group(con, {k: v for k, v in g.items() if k != "activities"})
                for act in g["activities"]:
                    save_activity(con, dict(act, group_id=gid))
            put_settings(con, {"year": year or max(presets.SETTINGS["year"], date.today().year)})
        kept = settings(con)["notify"]  # reminders added in a later release
        con.execute("UPDATE settings SET value=? WHERE key='notify'",
                    (json.dumps({**presets.SETTINGS["notify"], **kept}),))
        for k, v in (("theme", theme), ("year", year), ("name", name)):
            if v:
                put_settings(con, {k: v})
        open_on_first_day(con)
    keep_private()


def keep_private():
    """Only this person's account can open the data folder. Windows ignores chmod, so it gets its own command."""
    try:
        if os.name == "nt":
            me = "%s\\%s" % (os.environ["USERDOMAIN"], os.environ["USERNAME"])
            subprocess.run(["icacls", str(DATA), "/inheritance:r", "/grant:r", me + ":(OI)(CI)F",
                            "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"],  # and Windows itself, and administrators
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        else:
            os.chmod(DATA, 0o700)
    except (OSError, KeyError, subprocess.SubprocessError):
        pass


def open_on_first_day(con):
    """Set up before its year begins, a planner starts counting on 1 January, so the days before are never misses."""
    first = "%d-01-01" % settings(con)["year"]
    if date.today().isoformat() < first and not con.execute("SELECT 1 FROM entries").fetchone():
        con.execute("UPDATE activities SET started_on=?", (first,))


# ---------- validation ----------
def text(v, limit=200, required=None):
    v = str(v or "").strip()[:limit]
    if required and not v:
        raise Bad(required)
    return v


def number(v, lo=0, hi=1e6, name="number"):
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise Bad("Enter a %s." % name)
    if not lo <= v <= hi:
        raise Bad("That %s should be between %g and %g." % (name, lo, hi))
    return v


def clock(v):
    v = str(v or "")
    if v and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        raise Bad("Times look like 21:30.")
    return v


def day(v):
    try:
        d = date.fromisoformat(str(v))
    except ValueError:
        raise Bad("That date isn't valid.")
    if not 2000 <= d.year <= 2100:
        raise Bad("Pick a year between 2000 and 2100.")
    return d.isoformat()


# ---------- settings ----------
def settings(con):
    return {r["key"]: json.loads(r["value"]) for r in con.execute("SELECT * FROM settings")}


def put_settings(con, changes):
    cur = settings(con)
    for k, v in changes.items():
        if k not in presets.SETTINGS:
            raise Bad("Unknown setting: %s" % k)
        if k == "year":
            v = int(number(v, 2000, 2100, "year"))
        elif k in ("name", "theme"):
            v = text(v, 60)
        elif k == "email_to":
            v = text(v, 200)
            if v and not re.fullmatch(r"[^@\s,<>]+@[^@\s,<>]+\.[^@\s,<>]+", v):
                raise Bad("That email address doesn't look right.")
        elif k == "festivals_off":
            v = [text(x, 40) for x in v][:60]
        elif k == "quotes":
            v = [q for q in (text(x, 300) for x in v) if q][:200]
        elif k == "place":
            v = v and {"name": text(v["name"], 80), "region": text(v.get("region"), 120),
                       "lat": number(v["lat"], -90, 90), "lon": number(v["lon"], -180, 180)}
        elif k in ("festivals", "weather_look"):
            v = bool(v)
        elif k == "welcomed":
            v = bool(v)
        elif k == "notify":
            merged = dict(cur["notify"])
            for name, opts in v.items():
                if name not in merged:
                    raise Bad("Unknown reminder.")
                merged[name] = {**merged[name], **{
                    o: (clock(x) or "09:00") if o == "time" else bool(x)
                    for o, x in opts.items() if o in ("on", "time", "email", "desktop")}}
            v = merged
        con.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, json.dumps(v)))
    if "year" in changes and int(changes["year"]) != cur.get("year"):
        if not con.execute("SELECT 1 FROM entries").fetchone():
            con.execute("UPDATE activities SET started_on=?", (date.today().isoformat(),))
        open_on_first_day(con)


# ---------- groups, activities, goals ----------
def _write(con, table, fields, rid):
    if rid:
        cur = con.execute("UPDATE %s SET %s WHERE id=?" % (table, ",".join(k + "=?" for k in fields)),
                          [*fields.values(), rid])
        if not cur.rowcount:
            raise Bad("That item no longer exists.")
        return rid
    return con.execute("INSERT INTO %s(%s) VALUES(%s)" % (table, ",".join(fields), ",".join("?" * len(fields))),
                       list(fields.values())).lastrowid


def _next(con, table):
    return con.execute("SELECT COALESCE(MAX(position),0)+1 FROM %s" % table).fetchone()[0]


def save_group(con, g, rid=None):
    if not rid and con.execute("SELECT COUNT(*) FROM groups WHERE archived_on IS NULL").fetchone()[0] >= 8:
        raise Bad("Eight groups is the most that stay easy to tell apart. Archive one first.")
    f = dict(name=text(g.get("name"), 40, "Give the group a name."),
             color=int(number(g.get("color", 1), 1, 8, "colour")),
             nudge_after=int(number(g.get("nudge_after", 0), 0, 60, "number of days")),
             nudge_text=text(g.get("nudge_text"), 200))
    if not rid:
        f["position"] = _next(con, "groups")
    return _write(con, "groups", f, rid)


def save_activity(con, x, rid=None):
    kind = x.get("kind", "check")
    if kind not in KINDS:
        raise Bad("Unknown way of tracking.")
    target = 1 if kind == "check" else 0 if kind == "measure" else number(x.get("target"), 0.01, 1e6, "target")
    days = sorted({int(d) for d in x.get("days") or [] if 0 <= int(d) <= 6})
    per = x.get("per_week")
    per = int(number(per, 1, 7, "times per week")) if per else None
    md = x.get("month_day")
    md = int(number(md, 1, 31, "day of the month")) if md and not per else None
    if not days and not per and not md:
        raise Bad("Pick at least one day.")
    f = dict(group_id=int(number(x.get("group_id"), 1, 1e9, "group")),
             name=text(x.get("name"), 60, "Give the activity a name."), kind=kind, target=target,
             unit="min" if kind == "minutes" else text(x.get("unit"), 12), days=json.dumps(days or presets.EVERY),
             per_week=per, month_day=md, timer_minutes=int(number(x.get("timer_minutes") or 0, 0, 600, "timer length")),
             remind_at=clock(x.get("remind_at")), hint=text(x.get("hint"), 120), icon=text(x.get("icon"), 8))
    if not rid:
        f.update(position=_next(con, "activities"), started_on=date.today().isoformat())
        first = con.execute("SELECT MIN(started_on) FROM activities").fetchone()[0]
        if first and first > f["started_on"]:
            f["started_on"] = first  # the planner hasn't begun yet
    return _write(con, "activities", f, rid)


def save_goal(con, g, rid=None):
    steps = [dict(text=text(s.get("text"), 120), done=bool(s.get("done"))) for s in g.get("steps") or []][:30]
    f = dict(title=text(g.get("title"), 120, "Say what the goal is."),
             group_id=int(g["group_id"]) if g.get("group_id") else None,
             year=int(number(g.get("year"), 2000, 2100, "year")),
             month=int(number(g["month"], 1, 12, "month")) if g.get("month") else None,
             quarter=int(number(g["quarter"], 1, 4, "quarter")) if g.get("quarter") and not g.get("month") else None,
             why=text(g.get("why"), 300), steps=json.dumps([s for s in steps if s["text"]]),
             target=number(g.get("target", 1), 0.01, 1e9, "target"), unit=text(g.get("unit"), 16),
             activity_id=int(g["activity_id"]) if g.get("activity_id") else None,
             progress=number(g.get("progress") or 0, 0, 1e9, "progress"))
    return _write(con, "goals", f, rid)


SAVERS = {"groups": save_group, "activities": save_activity, "goals": save_goal}


def remove(con, table, rid):
    """Groups and activities are archived so their history survives. Goals are deleted."""
    if table == "goals":
        con.execute("DELETE FROM goals WHERE id=?", (rid,))
        return
    today = date.today().isoformat()
    con.execute("UPDATE %s SET archived_on=? WHERE id=?" % table, (today, rid))


def restore(con, table, rid):
    if table == "goals":
        raise Bad("Goals can't be restored.")
    row = con.execute("SELECT * FROM %s WHERE id=?" % table, (rid,)).fetchone()
    if not row:
        raise Bad("That item no longer exists.")
    if table == "groups" and con.execute(
            "SELECT COUNT(*) FROM groups WHERE archived_on IS NULL").fetchone()[0] >= 8:
        raise Bad("Eight groups is the maximum. Archive one first.")
    con.execute("UPDATE %s SET archived_on=NULL WHERE id=?" % table, (rid,))


def move(con, table, rid, step):
    if table not in ("groups", "activities"):
        raise Bad("That can't be reordered.")
    rows = con.execute("SELECT * FROM %s WHERE archived_on IS NULL ORDER BY position" % table).fetchall()
    me = next((r for r in rows if r["id"] == rid), None)
    if not me:
        raise Bad("That item no longer exists.")
    if table == "activities":
        rows = [r for r in rows if r["group_id"] == me["group_id"]]
    i = [r["id"] for r in rows].index(rid)
    j = i + (1 if step > 0 else -1)
    if 0 <= j < len(rows):
        con.execute("UPDATE %s SET position=? WHERE id=?" % table, (rows[j]["position"], rid))
        con.execute("UPDATE %s SET position=? WHERE id=?" % table, (me["position"], rows[j]["id"]))


# ---------- logging ----------
def log(con, aid, d, value=None, add_minutes=0):
    d = day(d)
    if d > (date.today() + timedelta(days=1)).isoformat():
        raise Bad("That day hasn't happened yet.")
    act = con.execute("SELECT * FROM activities WHERE id=?", (aid,)).fetchone()
    if not act:
        raise Bad("That activity no longer exists.")
    old = con.execute("SELECT * FROM entries WHERE activity_id=? AND date=?", (aid, d)).fetchone()
    minutes = (old["minutes"] if old else 0) + add_minutes
    if add_minutes:
        if act["kind"] == "minutes":
            value = (old["value"] if old else 0) + add_minutes
        elif act["kind"] == "check":
            value = 1
        elif old:
            value = old["value"]
        else:
            return  # a timer on a number you type yourself: nothing to record yet
    if value is None or value == "" or (act["kind"] != "measure" and act["kind"] != "limit" and float(value) == 0):
        con.execute("DELETE FROM entries WHERE activity_id=? AND date=?", (aid, d))
        return
    value = number(value, 0, 1e12, "value")
    target = old["target"] if old else act["target"]
    if d >= date.today().isoformat():
        target = act["target"]
    con.execute("INSERT OR REPLACE INTO entries VALUES(?,?,?,?,?)", (aid, d, value, target, minutes))


def save_journal(con, d, f):
    d = day(d)
    mood = f.get("mood")
    row = (d, int(number(mood, 1, 5, "mood")) if mood else None,
           *[text(f.get(k), 4000) for k in ("win", "fun", "care", "note")])
    if not any(row[1:]):
        con.execute("DELETE FROM journal WHERE date=?", (d,))
    else:
        con.execute("INSERT OR REPLACE INTO journal VALUES(?,?,?,?,?,?)", row)


# ---------- the day's three, gentle days, reviews, the year page ----------
def focus(con, x):
    rid = x.get("id")
    if x.get("remove"):
        con.execute("DELETE FROM focus WHERE id=?", (rid,))
        return
    if rid and "done" in x:
        con.execute("UPDATE focus SET done=? WHERE id=?", (int(bool(x["done"])), rid))
        return
    d = day(x["date"])
    if con.execute("SELECT COUNT(*) FROM focus WHERE date=?", (d,)).fetchone()[0] >= 3:
        raise Bad("Three is the limit. Finish or remove one first.")
    if rid:
        con.execute("UPDATE focus SET date=? WHERE id=?", (d, rid))
    else:
        con.execute("INSERT INTO focus(date,text) VALUES(?,?)", (d, text(x.get("text"), 120, "Write what matters.")))


def gentle(con, d, on):
    con.execute("INSERT OR IGNORE INTO gentle VALUES(?)" if on else "DELETE FROM gentle WHERE date=?", (day(d),))


def review(con, x):
    week = date.fromisoformat(day(x["week"]))
    con.execute("INSERT OR REPLACE INTO reviews VALUES(?,?,?,?)", (
        (week - timedelta(days=week.weekday())).isoformat(), *[text(x.get(k), 2000) for k in ("worked", "hard", "next")]))


def year_page(con, x):
    con.execute("INSERT OR REPLACE INTO years VALUES(?,?,?)", (
        int(number(x["year"], 2000, 2100, "year")), text(x.get("word"), 40), text(x.get("why"), 1000)))


def board(con, x):
    if x.get("remove"):
        con.execute("DELETE FROM board WHERE id=?", (x["id"],))
    elif x.get("id"):
        con.execute("UPDATE board SET caption=? WHERE id=?", (text(x.get("caption"), 80), x["id"]))
    else:
        year = int(number(x["year"], 2000, 2100, "year"))
        if con.execute("SELECT COUNT(*) FROM board WHERE year=?", (year,)).fetchone()[0] >= 24:
            raise Bad("The board holds 24 pictures. Remove one first.")
        try:
            raw = base64.b64decode(x["jpeg"], validate=True)
        except ValueError:
            raw = b""
        if raw[:3] != b"\xff\xd8\xff" or len(raw) > 3_000_000:
            raise Bad("That picture couldn't be added.")
        con.execute("INSERT INTO board(year,jpeg) VALUES(?,?)", (year, x["jpeg"]))


# ---------- timer ----------
def timer(con):
    r = con.execute("SELECT value FROM settings WHERE key='_timer'").fetchone()
    return json.loads(r["value"]) if r else None


def _set_timer(con, t):
    if t is None:
        con.execute("DELETE FROM settings WHERE key='_timer'")
    else:
        con.execute("INSERT OR REPLACE INTO settings VALUES('_timer',?)", (json.dumps(t),))


def elapsed(t):
    return t["elapsed"] + (time.time() - t["since"] if t["since"] else 0)


def timer_action(con, action, aid=None, minutes=None, d=None):
    t = timer(con)
    if action == "start":
        if t:
            raise Bad("A timer is already running. Finish or discard it first.")
        act = con.execute("SELECT * FROM activities WHERE id=? AND archived_on IS NULL", (aid,)).fetchone()
        if not act:
            raise Bad("That activity no longer exists.")
        mins = number(minutes or act["timer_minutes"] or 25, 1, 600, "timer length")
        _set_timer(con, {"activity_id": act["id"], "target": mins * 60, "elapsed": 0,
                         "since": time.time(), "date": day(d or date.today().isoformat()), "notified": False})
        return None
    if not t:
        raise Bad("No timer is running.")
    if action == "pause":
        _set_timer(con, {**t, "elapsed": elapsed(t), "since": None})
    elif action == "resume":
        _set_timer(con, {**t, "since": t["since"] or time.time()})
    elif action == "discard":
        _set_timer(con, None)
    elif action == "finish":
        secs, note = elapsed(t), None
        if secs > t["target"] + 3600:  # forgotten, not extra effort
            secs = t["target"]
            note = "The timer was left running, so only the planned %d minutes were logged." % (secs / 60)
        _set_timer(con, None)
        log(con, t["activity_id"], t["date"], add_minutes=max(1, round(secs / 60)))
        return note
    else:
        raise Bad("Unknown timer action.")


# ---------- reading everything ----------
def rows(con, table, order="id"):
    return [dict(r) for r in con.execute("SELECT * FROM %s ORDER BY %s" % (table, order))]


def load(con):
    acts = rows(con, "activities", "position")
    for x in acts:
        x["days"] = json.loads(x["days"])
    entries = {}
    for e in rows(con, "entries", "date"):
        entries.setdefault(e["date"], {})[e["activity_id"]] = {
            "v": e["value"], "t": e["target"], "m": e["minutes"]}
    s = {k: v for k, v in settings(con).items() if not k.startswith("_")}
    return dict(settings=s, groups=rows(con, "groups", "position"), activities=acts, entries=entries,
                journal={j.pop("date"): j for j in rows(con, "journal", "date")},
                goals=[{**g, "steps": json.loads(g["steps"])} for g in rows(con, "goals")], timer=timer(con),
                focus=rows(con, "focus"), gentle=[r["date"] for r in rows(con, "gentle", "date")],
                reviews={r.pop("week"): r for r in rows(con, "reviews", "week")},
                years={r.pop("year"): r for r in rows(con, "years", "year")},
                board=[dict(r) for r in con.execute("SELECT id, year, caption FROM board ORDER BY id")])


def export(con):
    out = {t: rows(con, t, "1") for t in TABLES}
    out["settings"] = [r for r in out["settings"] if not r["key"].startswith("_")]
    return {"app": "yearly-planner", "version": 1, "tables": out}


def restore_backup(con, blob):
    if not isinstance(blob, dict) or blob.get("app") != "yearly-planner" or not isinstance(blob.get("tables"), dict):
        raise Bad("That file isn't a planner backup.")
    con.execute("PRAGMA defer_foreign_keys=ON")
    for t in reversed(TABLES):
        con.execute("DELETE FROM %s" % t)
    try:
        for t in TABLES:
            cols = [r["name"] for r in con.execute("PRAGMA table_info(%s)" % t)]
            for r in blob["tables"].get(t, []):
                use = [c for c in cols if c in r]
                con.execute("INSERT INTO %s(%s) VALUES(%s)" % (t, ",".join(use), ",".join("?" * len(use))),
                            [r[c] for c in use])
        got = settings(con)
        for k, v in presets.SETTINGS.items():
            if k not in got:
                con.execute("INSERT INTO settings VALUES(?,?)", (k, json.dumps(v)))
        merged = {**presets.SETTINGS["notify"], **settings(con)["notify"]}
        con.execute("UPDATE settings SET value=? WHERE key='notify'", (json.dumps(merged),))
        load(con)
    except (sqlite3.Error, TypeError, KeyError, ValueError, AttributeError) as err:
        raise Bad("That backup is damaged, so nothing was changed. (%s)" % err)
