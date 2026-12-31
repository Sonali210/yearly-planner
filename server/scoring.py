"""Turns what was logged into scores between 0 and 1, and finds what needs a nudge.

An activity counts on a day when it was planned for that day, or when it was logged anyway.
"N times a week" activities only become due once the days left in the week (Mon-Sun)
are no more than the sessions still owed, so an open Tuesday is never marked as a miss.
On a gentle day nothing counts as missed; whatever was logged still counts.
"""
import calendar
from datetime import date, timedelta


def entry_score(kind, value, target):
    if kind == "measure":
        return 1.0
    if kind == "check":
        return 1.0 if value >= 1 else 0.0
    if not target:
        return 1.0
    if kind == "limit":
        return 1.0 if value <= target else max(0.0, 1 - (value - target) / (target * 0.5))
    return min(1.0, value / target)


def live(item, d):
    return not item["archived_on"] or d < item["archived_on"]


def month_date(act, d):
    """The day in d's month a monthly activity falls on; the 31st becomes the last day of shorter months."""
    return min(act["month_day"], calendar.monthrange(d.year, d.month)[1])


def begun(data, today):
    """False while the planner is set up but its first day hasn't come."""
    return not data["activities"] or min(a["started_on"] for a in data["activities"]) <= today.isoformat()


def due_on(act, d, done_before, done_this_month=False):
    """d is a date; done_before is how many times it was done earlier that week."""
    if act.get("month_day"):
        return d.day == month_date(act, d) and not done_this_month
    if act["per_week"]:
        return act["per_week"] - done_before >= 7 - d.weekday()
    return d.weekday() in act["days"]


def compute(data, today):
    """{date: {all, g: {group: score}, a: {activity: score}}} for every day so far."""
    groups = {g["id"]: g for g in data["groups"]}
    acts, entries, gentle = data["activities"], data["entries"], set(data.get("gentle", []))
    starts = [a["started_on"] for a in acts] + list(entries)
    if not starts:
        return {}
    d, out, week_done = date.fromisoformat(max(min(starts), "2000-01-01")), {}, {}
    month_done = set()
    last = max(today, date.fromisoformat(max(entries)) if entries else today)
    while d <= last:
        iso = d.isoformat()
        if d.weekday() == 0:
            week_done = {}
        if d.day == 1:
            month_done = set()
        logged, a_scores, g_scores = entries.get(iso, {}), {}, {}
        for a in acts:
            e = logged.get(a["id"])
            if e:
                s = entry_score(a["kind"], e["v"], e["t"])
            elif (iso not in gentle and a["started_on"] <= iso and live(a, iso) and live(groups[a["group_id"]], iso)
                  and due_on(a, d, week_done.get(a["id"], 0), a["id"] in month_done)):
                s = 0.0
            else:
                continue
            a_scores[a["id"]] = round(s, 3)
            g_scores.setdefault(a["group_id"], []).append(s)
            if s >= 0.999:
                week_done[a["id"]] = week_done.get(a["id"], 0) + 1
                month_done.add(a["id"])
        if a_scores:
            out[iso] = {"all": round(sum(a_scores.values()) / len(a_scores), 3), "a": a_scores,
                        "g": {g: round(sum(v) / len(v), 3) for g, v in g_scores.items()}}
        d += timedelta(days=1)
    return out


def average(scores, entries, start, end, today, group=None):
    """Mean daily score. Today only counts once something has been logged."""
    vals, d = [], start
    while d <= min(end, today):
        iso = d.isoformat()
        s = scores.get(iso)
        if s and (d != today or entries.get(iso)):
            v = s["all"] if group is None else s["g"].get(group)
            if v is not None:
                vals.append(v)
        d += timedelta(days=1)
    return sum(vals) / len(vals) if vals else None


def logged_on(data, iso):
    return bool(data["entries"].get(iso) or data["journal"].get(iso) or iso in data.get("gentle", []))


def streak(data, today):
    """Days logged in a row. One blank day doesn't break it; two do."""
    d = today if logged_on(data, today.isoformat()) else today - timedelta(days=1)
    n = blank = 0
    while blank < 2:
        if logged_on(data, d.isoformat()):
            n, blank = n + 1, 0
        else:
            blank += 1
        d -= timedelta(days=1)
    return n


def neglected(data, scores, today):
    """Groups that have gone quiet for longer than their owner allows."""
    out = []
    for g in data["groups"]:
        iso = today.isoformat()
        mine = [a for a in data["activities"] if a["group_id"] == g["id"] and live(a, iso)]
        if not g["nudge_after"] or not live(g, iso) or not mine:
            continue
        done = [d for d, s in scores.items() if any(s["a"].get(a["id"], 0) > 0 for a in mine)]
        since = date.fromisoformat(max(done) if done else min(a["started_on"] for a in mine))
        gap = (today - since).days
        if gap >= g["nudge_after"]:
            out.append(dict(group_id=g["id"], group=g["name"], days=gap, ever=bool(done),
                            idea=g["nudge_text"] or "Smallest useful step: %s." % mine[0]["name"]))
    return sorted(out, key=lambda x: -x["days"])


def nudges(data, scores, today, hour):
    if today.isoformat() in data.get("gentle", []) or not begun(data, today):
        return []
    out = []
    for n in neglected(data, scores, today)[:3]:
        gap = "%d day%s" % (n["days"], "" if n["days"] == 1 else "s")
        out.append(dict(key="group-%d" % n["group_id"], group_id=n["group_id"], text=(
            "%s without anything for %s. %s" % (gap, n["group"], n["idea"])) if n["ever"] else
            "Nothing logged for %s yet. %s" % (n["group"], n["idea"])))
    yday = (today - timedelta(days=1)).isoformat()
    if yday in scores and not logged_on(data, yday):
        out.append(dict(key="yesterday", date=yday, text="Yesterday's page is blank. It takes a minute to fill in."))
    monday = today - timedelta(days=today.weekday())
    if today.weekday() >= 4 and monday.isoformat() not in data.get("reviews", {}) and data["entries"]:
        out.append(dict(key="review", review=True, text="Your week is ready to look back on. Three questions, five minutes."))
    return out
