"""Email and desktop notifications. The email password lives in data/smtp.json, readable only by you."""
import json
import os
import platform
import shutil
import smtplib
import ssl
import subprocess
from datetime import date, timedelta
from email.message import EmailMessage
from html import escape

from . import daily, db, scoring


def smtp_path():
    return db.DATA / "smtp.json"


def smtp_config():
    try:
        return json.loads(smtp_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_smtp(c):
    old = smtp_config()
    new = dict(host=db.text(c.get("host"), 200), port=int(db.number(c.get("port") or 465, 1, 65535, "port")),
               user=db.text(c.get("user"), 200),
               password=str(c.get("password") or "").strip())
    if not new["password"] and (new["host"], new["user"]) == (old.get("host"), old.get("user")):
        new["password"] = old.get("password", "")
    if "gmail" in new["host"]:
        new["password"] = new["password"].replace(" ", "")  # Google shows app passwords with spaces
    fd = os.open(str(smtp_path()), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(new, f)


def smtp_public():
    c = smtp_config()
    return dict(host=c.get("host", ""), port=c.get("port", 465), user=c.get("user", ""), ready=bool(c.get("host")))


def send_email(to, subject, plain, html):
    c = smtp_config()
    if not c.get("host") or not to:
        raise db.Bad("Add your email address and mail server first.")
    m = EmailMessage()
    m["Subject"], m["To"], m["From"] = subject, to, c.get("user") if "@" in c.get("user", "") else to
    m.set_content(plain)
    m.add_alternative(html, subtype="html")
    ctx, port, local = ssl.create_default_context(), c["port"], c["host"] in ("localhost", "127.0.0.1")
    try:
        with (smtplib.SMTP_SSL(c["host"], port, timeout=20, context=ctx) if port == 465
              else smtplib.SMTP(c["host"], port, timeout=20)) as s:
            if port != 465 and not local:
                s.starttls(context=ctx)
            if c.get("password"):
                s.login(c["user"], c["password"])
            s.send_message(m)
    except smtplib.SMTPAuthenticationError:
        raise db.Bad("The mail server refused the sign-in. Gmail needs an app password, not your normal one.")
    except (OSError, smtplib.SMTPException) as err:
        raise db.Bad("The email didn't send: %s" % err)


def desktop(title, body):
    """Shows a notification on the computer running the planner. Returns False if it can't."""
    try:
        if platform.system() == "Darwin":
            script = "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv)\nend run"
            cmd = ["osascript", "-e", script, title, body]
        elif shutil.which("notify-send"):
            cmd = ["notify-send", "--", title, body]
        else:
            return False
        return subprocess.run(cmd, timeout=10, capture_output=True).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ---------- what the messages say ----------
def layout(theme, title, blocks, url):
    c = theme["colors"]
    body = "".join(blocks)
    return ("<div style='background:%s;padding:28px 12px'><div style='max-width:520px;margin:auto;background:%s;"
            "color:%s;border-radius:6px;padding:28px;font:16px/1.55 -apple-system,Segoe UI,Arial,sans-serif'>"
            "<h1 style='font:400 27px/1.2 Georgia,serif;margin:0 0 16px'>%s</h1>%s"
            "<p style='margin:24px 0 0'><a href='%s' style='background:%s;color:%s;padding:11px 18px;"
            "border-radius:5px;text-decoration:none'>Open my planner</a></p>"
            "<p style='margin:22px 0 0;opacity:.75;font-size:14px'>%s</p></div></div>") % (
        c["page"], c["paper"], c["ink"], escape(title), body, escape(url), c["accent"], c["on_accent"],
        escape(theme["words"]["signoff"]))


def para(t):
    return "<p style='margin:0 0 12px'>%s</p>" % escape(t)


def bullets(items):
    return "<ul style='margin:0 0 14px;padding-left:20px'>%s</ul>" % "".join("<li>%s</li>" % escape(i) for i in items)


def bar(theme, name, now, before):
    c, pct = theme["colors"], round(now * 100)
    diff = "" if before is None else " (%+d)" % (pct - round(before * 100))
    return ("<p style='margin:0 0 3px'>%s: <b>%d%%</b>%s</p><div style='background:%s;border-radius:4px;"
            "margin:0 0 12px'><div style='width:%d%%;height:9px;border-radius:4px;background:%s'></div></div>") % (
        escape(name), pct, diff, c["line"], max(pct, 1), c["accent"])


def compose(kind, data, scores, theme, today, url, events=()):
    """Returns (subject, short text, html) or None when there is nothing worth saying."""
    w, iso = theme["words"], today.isoformat()
    name = data["settings"]["name"]
    if kind == "morning":
        monday = today - timedelta(days=today.weekday())
        due, open_ = [], []
        live_groups = {g["id"] for g in data["groups"] if scoring.live(g, iso)}
        for a in data["activities"]:
            if not scoring.live(a, iso) or a["group_id"] not in live_groups:
                continue
            done = sum(1 for i in range(today.weekday()) if
                       scores.get((monday + timedelta(days=i)).isoformat(), {"a": {}})["a"].get(a["id"], 0) >= .999)
            month = any(scores.get(today.replace(day=n).isoformat(), {"a": {}})["a"].get(a["id"], 0) >= .999
                        for n in range(1, today.day))
            if scoring.due_on(a, today, done, month):
                due.append(a["name"])
            elif a["per_week"] and done < a["per_week"]:
                open_.append("%s (%d of %d this week)" % (a["name"], done, a["per_week"]))
        top = [f["text"] for f in data.get("focus", []) if f["date"] == iso and not f["done"]]
        if iso in data.get("gentle", []) or not (due or open_ or top or events):
            return None
        subject = "%s: %d planned today" % (w["morning"], len(due))
        q = daily.quote(data["settings"], today)
        blocks = [para("Good morning%s." % (", " + name if name else "")), para(daily.line(data, scores, today, events)),
                  "<p style='margin:0 0 4px;font-weight:600'>Quote of the day</p><blockquote style='margin:0 0 18px;padding:0;font:400 19px/1.45 Georgia,serif'>%s%s</blockquote>" % (
                      escape(q["text"]), "<br><span style='font-size:14px;opacity:.75'>%s</span>" % escape(q["by"]) if q["by"] else "")]
        on = [e for e in events if e["start"][:10] <= iso <= e["end"][:10] and not (e["allday"] and e["end"][:10] == iso)]
        if on:
            blocks += [para("On your calendar:"), bullets(["%s %s" % ("All day:" if e["allday"] else e["start"][11:], e["title"]) for e in on])]
        if top:
            blocks += [para("What matters most today:"), bullets(top)]
        if due:
            blocks += [para("Planned for today:"), bullets(due)]
        if open_:
            blocks += [para("Any day this week:"), bullets(open_)]
        return subject, "Today: " + ", ".join(top or due or open_ or [e["title"] for e in on] or ["a clear day"]), layout(theme, w["morning"], blocks, url)
    if kind == "night":
        if data["journal"].get(iso):
            return None
        left = [a["name"] for a in data["activities"] if scores.get(iso, {"a": {}})["a"].get(a["id"]) == 0]
        short = "Two minutes to log today" + (". Still open: " + ", ".join(left[:4]) if left else ".")
        blocks = [para("Two minutes to log today, then you're done.")]
        if left:
            blocks += [para("Still open:"), bullets(left)]
        return w["night"], short, layout(theme, w["night"], blocks, url)
    if kind == "nudge":
        if iso in data.get("gentle", []):
            return None
        quiet = scoring.neglected(data, scores, today)
        if not quiet:
            return None
        n = quiet[0]
        line = ("It's been %d day%s since anything for %s." % (n["days"], "" if n["days"] == 1 else "s", n["group"])
                if n["ever"] else "Nothing logged for %s yet." % n["group"])
        rest = ["%s: %d days" % (x["group"], x["days"]) for x in quiet[1:]]
        blocks = [para(line), para(n["idea"])] + ([para("Also quiet:"), bullets(rest)] if rest else [])
        return "%s: %s" % (w["nudge"], n["group"]), line + " " + n["idea"], layout(theme, w["nudge"], blocks, url)
    if kind == "weekly":
        mon = today - timedelta(days=today.weekday())
        prev = mon - timedelta(days=7)

        def avg(s, g=None):
            return scoring.average(scores, data["entries"], s, s + timedelta(days=6), today, g)
        now, before = avg(mon), avg(prev)
        if now is None:
            return None
        per = [(g["name"], avg(mon, g["id"]), avg(prev, g["id"])) for g in data["groups"]]
        per = sorted([p for p in per if p[1] is not None], key=lambda p: -p[1])
        blocks = [bar(theme, "Overall", now, before)] + [bar(theme, *p) for p in per]
        if len(per) > 1:
            blocks.append(para("Strongest: %s. Give next week's first free hour to %s." % (per[0][0], per[-1][0])))
        if mon.isoformat() not in data.get("reviews", {}):
            blocks.append(para("Take five minutes for the weekly review: what worked, what got in the way, what's next."))
        subject = "%s: %d%%" % (w["weekly"], round(now * 100))
        return subject, subject, layout(theme, w["weekly"], blocks, url)


# ---------- calendar ----------
def calendar(data):
    """An .ics file so phone calendars can remind you even when this computer is off."""
    def clean(t):
        return t.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", " ")
    year, today = data["settings"]["year"], date.today()
    start = max(today, date(year, 1, 1))
    names = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//yearly-planner//EN"]

    def event(uid, title, at, days, month_day=None):
        first = next(d for d in (start + timedelta(days=i) for i in range(62))
                     if (d.day == month_day if month_day else d.weekday() in days))
        rule = "FREQ=MONTHLY;BYMONTHDAY=%d" % month_day if month_day else "FREQ=WEEKLY;BYDAY=" + ",".join(names[d] for d in days)
        stamp = first.strftime("%Y%m%d") + "T" + at.replace(":", "") + "00"
        out.extend(["BEGIN:VEVENT", "UID:%s@yearly-planner" % uid, "DTSTAMP:%s" % today.strftime("%Y%m%dT000000Z"),
                    "DTSTART:" + stamp, "DURATION:PT15M", "SUMMARY:" + clean(title),
                    "RRULE:%s;UNTIL=%d1231T235959" % (rule, year),
                    "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + clean(title), "TRIGGER:PT0M", "END:VALARM",
                    "END:VEVENT"])
    if start.year <= year:
        night = data["settings"]["notify"]["night"]
        if night["on"]:
            event("night", "Log today in my planner", night["time"], list(range(7)))
        dead = {g["id"] for g in data["groups"] if g["archived_on"]}
        for a in data["activities"]:
            if a["remind_at"] and not a["archived_on"] and a["group_id"] not in dead:
                event("activity-%d" % a["id"], a["name"], a["remind_at"], a["days"], a["month_day"])
    return "\r\n".join(out + ["END:VCALENDAR", ""])
