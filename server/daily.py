"""The day's look, quote and personal line."""
import json
from datetime import date, timedelta

from . import db, scoring, themes


def _json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def festivals():
    return [f for f in _json(db.ROOT / "festivals.json") if themes.colors_ok(f.get("colors")) and f.get("id")]


def festival(settings, today):
    if not settings.get("festivals", True):
        return None
    iso, md = today.isoformat(), today.strftime("%m-%d")
    for f in festivals():
        if f["id"] in settings.get("festivals_off", []):
            continue
        if any(a <= iso <= b for a, b in f.get("dates", [])) or md in f.get("yearly", []):
            return f
    return None


def dress(base, f):
    """The person's own theme, in festival colours. Their font, words and meters stay."""
    return {**base, "colors": f["colors"], "mode": f["mode"], "motif": f["motif"]} if f else base


def look(settings, today):
    return dress(themes.get(settings["theme"]), festival(settings, today))


def quote(settings, today):
    own = [q for q in settings.get("quotes", []) if q]
    if own and today.toordinal() % 2 == 0:  # every other day, one of their own
        text, _, by = own[today.toordinal() // 2 % len(own)].partition(" -- ")
        return {"text": text, "by": by}
    built_in = _json(db.ROOT / "server" / "quotes.json")
    # 13 shares no factor with the list length, so every quote is used once before any repeats
    text, by = built_in[today.toordinal() * 13 % len(built_in)]
    return {"text": text, "by": by}


def line(data, scores, today, events):
    """One sentence written for this person, from what they really logged. It stays the same all day."""
    s = data["settings"]
    n = ", " + s["name"] if s["name"] else ""
    iso, tomorrow = today.isoformat(), (today + timedelta(days=1)).isoformat()
    f = festival(s, today)
    if f:
        return "%s%s. %s" % (f["greeting"], n, f["line"])
    for e in events:
        if e["flight"] and e["start"][:10] == iso:
            return "Travel day%s. Getting there is enough for today." % n
        if e["flight"] and e["start"][:10] == tomorrow:
            return "You fly tomorrow%s. Pack first, then everything else." % n
    if iso in data.get("gentle", []):
        return "Go softly today%s. Resting is part of the plan." % n
    out = []
    left = (date(s["year"], 1, 1) - today).days
    if 0 < left <= 31:
        out.append("%d day%s until %d%s. You're early, and that counts." % (left, "" if left == 1 else "s", s["year"], n))
    yday = scores.get((today - timedelta(days=1)).isoformat())
    if yday and yday["all"] >= .75:
        out.append("You finished %d%% of yesterday's plan%s. Carry a little of that into today." % (round(yday["all"] * 100), n))
    shown = sum(scoring.logged_on(data, (today - timedelta(days=i)).isoformat()) for i in range(1, 8))
    if shown >= 4:
        out.append("You showed up %d of the last 7 days%s. That's how years get good." % (shown, n))
    week = [(scoring.average(scores, data["entries"], today - timedelta(days=7), today - timedelta(days=1), today, g["id"]), g["name"])
            for g in data["groups"] if not g["archived_on"]]
    week = [w for w in week if w[0] is not None and w[0] >= .6]
    if week:
        out.append("%s has been your strongest area this week%s. Lend some of it to the rest." % (max(week)[1], n))
    word = data.get("years", {}).get(today.year, {}).get("word")
    if word:
        out.append("Your word for the year is %s%s. Where does it fit today?" % (word, n))
    if today.weekday() == 0:
        out.append("New week, clean page%s. What would make Friday feel good?" % n)
    out = out or [t % n for t in (
        "One small thing done beats ten planned%s.", "Start with the thing you'd be proudest of tonight%s.",
        "You only need the next step%s, not the whole staircase.", "Be on your own side today%s.",
        "Do it a little, do it badly, but begin%s.", "Future you is already grateful%s.",
        "Make room for one thing that's just for you%s.")]
    return out[today.toordinal() % len(out)]
