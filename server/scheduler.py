"""Checks twice a minute whether a reminder is due. If the computer was asleep, it catches up for 3 hours."""
import threading
import time
from datetime import datetime, timedelta

from . import daily, db, feeds, messages, scoring

GRACE = timedelta(hours=3)


def due(at, now):
    h, m = map(int, at.split(":"))
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return t <= now < t + GRACE


def claim(key):
    """True once per key, so nothing is ever sent twice."""
    with db.connect() as con:
        return con.execute("INSERT OR IGNORE INTO sent VALUES(?,?)", (key, time.time())).rowcount == 1


def deliver(message, opts, to):
    subject, short, html = message
    errors = []
    if opts["desktop"]:
        messages.desktop(subject, short)
    if opts["email"] and to and messages.smtp_public()["ready"]:
        try:
            messages.send_email(to, subject, short, html)
        except db.Bad as err:
            errors.append(str(err))
    return errors


def tick(now, url):
    today, iso = now.date(), now.date().isoformat()
    with db.connect() as con:
        data = db.load(con)
        t = data["timer"]
        ring = t and t["since"] and not t["notified"] and db.elapsed(t) >= t["target"]
        if ring:
            db._set_timer(con, {**t, "notified": True})
    if ring:
        name = next((a["name"] for a in data["activities"] if a["id"] == t["activity_id"]), "Timer")
        messages.desktop("Time's up", "%s: %d minutes done." % (name, t["target"] / 60))
    notify, to = data["settings"]["notify"], data["settings"]["email_to"]
    ready = [k for k in ("morning", "nudge", "night", "weekly") if notify[k]["on"] and due(notify[k]["time"], now)
             and (k != "weekly" or today.weekday() == 6)]
    acts = [a for a in data["activities"] if iso not in data["gentle"] and notify["activity"]["on"] and a["remind_at"] and due(a["remind_at"], now)]
    if not scoring.begun(data, today):
        ready, acts = [], []
    events = feeds.public()["events"]
    soon = [x for x in upcoming(events, now) if notify[x[0]]["on"]]
    if not ready and not acts and not soon:
        return
    scores, theme = scoring.compute(data, today), daily.look(data["settings"], today)
    for kind, key, title, body in soon:
        if claim(key):
            html = messages.layout(theme, title, [messages.para(body)], url)
            for err in deliver((title, body, html), notify[kind], to):
                print("  Reminder email failed: " + err, flush=True)
    for k in ready:
        if claim("%s:%s" % (k, iso)):
            msg = messages.compose(k, data, scores, theme, today, url, events)
            for err in deliver(msg, notify[k], to) if msg else []:
                print("  Reminder email failed: " + err, flush=True)
    dead = {g["id"] for g in data["groups"] if g["archived_on"]}
    for a in acts:
        if a["archived_on"] or a["group_id"] in dead or (
                today.day != scoring.month_date(a, today) if a["month_day"]
                else not a["per_week"] and today.weekday() not in a["days"]):
            continue
        if data["entries"].get(iso, {}).get(a["id"]) or not claim("activity-%d:%s" % (a["id"], iso)):
            continue
        body = a["hint"] or "It's on your plan for today."
        html = messages.layout(theme, a["name"], [messages.para(body)], url)
        for err in deliver((a["name"], body, html), notify["activity"], to):
            print("  Reminder email failed: " + err, flush=True)


def upcoming(events, now):
    """Flights: the evening before and four hours ahead. Everything else with a time: ten minutes ahead."""
    out = []
    for e in events:
        if e["allday"]:
            continue
        t = datetime.fromisoformat(e["start"])
        if not now < t < now + timedelta(hours=36):
            continue
        key, at = "%s:%s" % (e["title"], e["start"]), t.strftime("%H:%M")
        where = " " + e["place"] + "." if e["place"] else ""
        if e["flight"]:
            if t - now <= timedelta(hours=4):
                out.append(("flight", "flight-soon:" + key, "Time to get going: " + e["title"],
                            "It leaves at %s.%s Passport or ID, charger, tickets." % (at, where)))
            elif t.date() == now.date() + timedelta(days=1) and now.hour >= 19:
                out.append(("flight", "flight-eve:" + key, "Tomorrow: " + e["title"],
                            "It leaves at %s.%s Pack tonight and check in online." % (at, where)))
        elif t - now <= timedelta(minutes=10):
            out.append(("meeting", "meeting:" + key, e["title"], "Starts at %s.%s" % (at, where)))
    return out


def start(url):
    def loop():
        while True:
            try:
                tick(datetime.now(), url)
            except Exception as err:  # one bad tick must not end reminders for good
                print("  Reminder check failed: %r" % err, flush=True)
            time.sleep(30)
    threading.Thread(target=loop, daemon=True).start()
