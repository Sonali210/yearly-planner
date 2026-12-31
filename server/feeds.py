"""The only things the planner fetches from the internet, and only once the person turns them on:
their own calendar, read-only, from a private address they paste in; and weather from open-meteo.com."""
import calendar as cal
import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone, tzinfo

from . import db

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python 3.8
    ZoneInfo = None

WD = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
FLIGHT = re.compile(r"\bflights?\b|\bfly(ing)? to\b|✈|🛫|\b(6E|AI|IX|UK|SG|QP|EK|QR|EY|SQ|LH|BA|AF|KL|TG|MH|CX|UA|DL|AA)[ -]?\d{2,4}\b", re.I)
NOT_FLIGHT = re.compile(r"flight (of stairs|simulator|club)|in-?flight", re.I)
_cache = None


# ---------- storage: the address is as private as a password ----------
def _write(name, value):
    db.DATA.mkdir(parents=True, exist_ok=True)
    tmp = str(db.DATA / (name + ".tmp"))
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(value, f)
    os.replace(tmp, str(db.DATA / name))


def _read(name, default):
    try:
        return json.loads((db.DATA / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def cache():
    global _cache
    if _cache is None:
        _cache = {"events": [], "error": "", "updated": 0, "weather": None, **_read("feeds.json", {})}
    return _cache


def public():
    c = cache()
    fresh = c["weather"] and time.time() - c["weather"]["at"] < 3 * 3600
    return {"events": c["events"], "weather": c["weather"] if fresh else None,
            "calendar": {"count": len(_read("calendar.json", [])), "error": c["error"], "updated": c["updated"]}}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "yearly-planner"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read(20_000_001)
    if len(raw) > 20_000_000:
        raise ValueError("too large")
    return raw.decode("utf-8", "replace")


# ---------- calendar ----------
def connect(urls):
    clean = []
    for u in urls:
        u = re.sub(r"^webcal://", "https://", str(u).strip())
        if u and (not u.startswith("https://") or len(u) > 1000):
            raise db.Bad("A calendar address starts with https:// and usually ends in .ics.")
        if u and u not in clean:
            clean.append(u)
    if not clean:
        raise db.Bad("Paste your calendar's secret address first.")
    if len(clean) > 5:
        raise db.Bad("Five calendars is the most.")
    events = _load(clean)  # raises before anything is saved
    _write("calendar.json", clean)
    _store(events=events, error="", updated=time.time())


def disconnect():
    _write("calendar.json", [])
    _store(events=[], error="", updated=0)


def _store(**changes):
    cache().update(changes)
    _write("feeds.json", cache())


def _load(urls):
    today, out = date.today(), {}
    for u in urls:
        try:
            raw = fetch(u)
        except urllib.error.HTTPError as e:
            raise db.Bad("The calendar refused that address (%d). Copy the secret address again." % e.code)
        except (OSError, ValueError, http.client.HTTPException):
            raise db.Bad("The calendar couldn't be reached. Check the address and your connection.")
        if "BEGIN:VCALENDAR" not in raw[:2000]:
            raise db.Bad("That address isn't a calendar. In Google Calendar, use the one called “Secret address in iCal format”.")
        for e in parse(raw, today - timedelta(days=31), today + timedelta(days=370)):
            out[(e["title"], e["start"])] = e  # the same meeting on two calendars shows once
    return sorted(out.values(), key=lambda e: (e["start"], e["title"]))[:3000]


def refresh_calendar():
    urls = _read("calendar.json", [])
    if urls:
        try:
            _store(events=_load(urls), error="", updated=time.time())
        except db.Bad as err:
            _store(error=str(err))  # keep showing the last good copy


def _zone(name):
    name = {"India Standard Time": "Asia/Kolkata", "GMT Standard Time": "Europe/London", "UTC": "UTC",
            "Eastern Standard Time": "America/New_York", "Pacific Standard Time": "America/Los_Angeles",
            "Central Standard Time": "America/Chicago", "W. Europe Standard Time": "Europe/Berlin",
            "Singapore Standard Time": "Asia/Singapore", "Arabian Standard Time": "Asia/Dubai"}.get(name, name)
    if name == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(name) if ZoneInfo and name else None
    except Exception:  # unknown zone: treat the time as local
        return None


class CalendarZone(tzinfo):
    """A time zone as the calendar itself describes it. Windows has no list of zones for Python to look names up in."""

    def __init__(self, parts):
        self.changes = []  # (local time it begins, offset before, offset after)
        for p in parts:
            start = datetime.strptime(p["DTSTART"][:15], "%Y%m%dT%H%M%S")
            before, after = _offset(p["TZOFFSETFROM"]), _offset(p["TZOFFSETTO"])
            times = _repeat(p["RRULE"], start, None, datetime(2101, 1, 1)) if "RRULE" in p else [start]
            self.changes += [(t, before, after) for t in times]
        self.changes.sort(key=lambda c: c[0])
        if not self.changes:
            raise ValueError("no offsets")

    def utcoffset(self, t):
        now = self.changes[0][1]
        for begins, _, after in self.changes:
            if t.replace(tzinfo=None) < begins:
                break
            now = after
        return now

    def dst(self, t):
        return timedelta(0)

    def tzname(self, t):
        return None

    def fromutc(self, t):
        guess = t + self.utcoffset(t)
        return t + self.utcoffset(guess)


def _offset(v):
    v = v.strip()
    n = timedelta(hours=int(v[1:3]), minutes=int(v[3:5]))
    return -n if v[0] == "-" else n


def _described(lines):
    """{name: zone} for every zone the calendar file spells out."""
    out, name, parts, part = {}, None, None, None
    for ln in lines:
        head, _, value = ln.partition(":")
        key, value = head.split(";")[0].upper(), value.strip()
        if ln.strip() == "BEGIN:VTIMEZONE":
            name, parts = None, []
        elif parts is None:
            continue
        elif ln.strip() == "END:VTIMEZONE":
            try:
                out[name] = CalendarZone(parts)
            except (KeyError, ValueError, IndexError):
                pass
            parts = None
        elif key == "BEGIN":
            part = {}
        elif key == "END" and part is not None:
            parts.append(part)
            part = None
        elif part is not None:
            part[key] = value
        elif key == "TZID":
            name = value
    return out


def _when(value, params, default_zone):
    """(naive time in the event's own zone, zone, is it a whole day)"""
    v = value.strip()
    if len(v) == 8:
        return datetime.strptime(v, "%Y%m%d"), None, True
    t = datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
    return t, timezone.utc if v.endswith("Z") else params.get("ZONE") or default_zone, False


def _local(t, zone):
    return t.replace(tzinfo=zone).astimezone().replace(tzinfo=None) if zone else t


def _text(v):
    return re.sub(r"\\([\\;,nN])", lambda m: " " if m.group(1) in "nN" else m.group(1), v).strip()


def parse(raw, lo, hi):
    lines = re.sub(r"\r?\n[ \t]", "", raw).splitlines()
    zone, events, cur, depth = None, [], None, 0
    zones, described = {}, _described(lines)

    def find(name):
        if name not in zones:
            zones[name] = _zone(name) or described.get(name)
        return zones[name]
    for ln in lines:
        head, _, value = ln.partition(":")
        while head.count('"') % 2:  # a colon inside a quoted parameter
            more, _, value = value.partition(":")
            head += ":" + more
        name, *ps = head.split(";")
        name = name.upper()
        params = {k.upper(): v.strip('"') for k, _, v in (p.partition("=") for p in ps)}
        if "TZID" in params:
            params["ZONE"] = find(params["TZID"])
        if name == "X-WR-TIMEZONE":
            zone = find(value.strip())
        elif name == "BEGIN" and value.strip() == "VEVENT":
            cur, depth = {"EXDATE": []}, 0
        elif cur is None:
            continue
        elif name == "BEGIN":
            depth += 1
        elif name == "END" and value.strip() != "VEVENT":
            depth -= 1
        elif name == "END":
            events.append(cur)
            cur = None
        elif depth == 0 and name == "EXDATE":
            cur["EXDATE"] += [(v, params) for v in value.split(",")]
        elif depth == 0:
            cur[name] = (value, params)
    moved = {}
    for e in events:
        if "RECURRENCE-ID" in e and "UID" in e:
            moved.setdefault(e["UID"][0], set()).add(_key(*e["RECURRENCE-ID"], zone))
    out = []
    for e in events:
        try:
            out += _occurrences(e, moved, zone, lo, hi)
        except (ValueError, KeyError, OverflowError, OSError):
            continue  # one odd event shouldn't hide the rest
    return out


def _key(value, params, zone):
    t, z, _ = _when(value, params, zone)
    return _local(t, z)


def _occurrences(e, moved, zone, lo, hi):
    if e.get("STATUS", ("",))[0].strip() == "CANCELLED" or "DTSTART" not in e:
        return []
    start, z, allday = _when(*e["DTSTART"], zone)
    if "DTEND" in e:
        end, ez, _ = _when(*e["DTEND"], zone)
        length = _local(end, ez) - _local(start, z)
    else:
        m = re.fullmatch(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:\d+S)?)?", e.get("DURATION", ("",))[0].strip())
        w, d, h, mi = (int(x or 0) for x in m.groups()) if m else (0, 1 if allday else 0, 0, 0)
        length = timedelta(weeks=w, days=d, hours=h, minutes=mi)
    title = _text(e.get("SUMMARY", ("Busy",))[0])[:150] or "Busy"
    skip = {_key(v, p, zone) for v, p in e["EXDATE"]}
    if "RECURRENCE-ID" not in e:
        skip |= moved.get(e.get("UID", ("",))[0], set())
    first, last = datetime.combine(lo, datetime.min.time()), datetime.combine(hi, datetime.min.time())
    times = _repeat(e["RRULE"][0], start, z, last + timedelta(days=2)) if "RRULE" in e and "RECURRENCE-ID" not in e else [start]
    out = []
    for t in times:
        t = _local(t, z)
        if t in skip or t + length < first or t > last:
            continue
        out.append(dict(title=title, start=t.isoformat(timespec="minutes"), end=(t + length).isoformat(timespec="minutes"),
                        allday=allday, place=_text(e.get("LOCATION", ("",))[0])[:120],
                        flight=bool(FLIGHT.search(title)) and not NOT_FLIGHT.search(title)))
    return out


def _month_days(y, m, rule, start):
    n = cal.monthrange(y, m)[1]
    if "BYMONTHDAY" in rule:
        days = [int(d) if int(d) > 0 else n + 1 + int(d) for d in rule["BYMONTHDAY"].split(",")]
    elif "BYDAY" in rule:
        days = []
        for part in rule["BYDAY"].split(","):
            nth, wd = int(part[:-2] or 0), WD.index(part[-2:])
            hits = [d for d in range(1, n + 1) if date(y, m, d).weekday() == wd]
            days += hits if not nth else hits[nth - 1:nth] if nth > 0 else hits[nth:][:1] if -nth <= len(hits) else []
        if "BYSETPOS" in rule:
            days, picks = sorted(days), [int(p) for p in rule["BYSETPOS"].split(",")]
            days = [days[p - 1 if p > 0 else p] for p in picks if 0 < abs(p) <= len(days)]
    else:
        days = [start.day]
    return [datetime(y, m, d, start.hour, start.minute, start.second) for d in sorted(set(days)) if 1 <= d <= n]


def _repeat(text, start, z, stop):
    rule = dict(p.split("=", 1) for p in text.strip().upper().split(";") if "=" in p)
    step, count = max(1, int(rule.get("INTERVAL", 1))), int(rule.get("COUNT", 0))
    if "UNTIL" in rule:
        u = rule["UNTIL"]
        until = datetime.strptime(u[:8], "%Y%m%d") + timedelta(hours=23, minutes=59)
        if len(u) > 8:
            until = datetime.strptime(u[:15], "%Y%m%dT%H%M%S")
            if u.endswith("Z") and z:
                until = until.replace(tzinfo=timezone.utc).astimezone(z).replace(tzinfo=None)
        stop = min(stop, until)
    freq, months = rule.get("FREQ"), [int(m) for m in rule.get("BYMONTH", "").split(",") if m]
    days = [WD.index(d[-2:]) for d in rule.get("BYDAY", "").split(",") if d]
    out, i = [], 0
    while i < 20000:
        if freq == "DAILY":
            base = start + timedelta(days=i * step)
            batch = [base] if not days or base.weekday() in days else []
        elif freq == "WEEKLY":
            base = start - timedelta(days=start.weekday()) + timedelta(weeks=i * step)
            batch = [base + timedelta(days=d) for d in sorted(days or [start.weekday()])]
        elif freq == "MONTHLY":
            k = start.year * 12 + start.month - 1 + i * step
            base = datetime(k // 12, k % 12 + 1, 1)
            batch = _month_days(base.year, base.month, rule, start)
        elif freq == "YEARLY":
            base = datetime(start.year + i * step, 1, 1)
            batch = [t for m in months or [start.month] for t in _month_days(base.year, m, rule, start)]
        else:
            return [start]
        if base > stop:
            break
        for t in batch:
            if t < start or t > stop or (months and t.month not in months):
                continue
            out.append(t)
            if count and len(out) >= count:
                return out
        i += 1
    return out


# ---------- weather ----------
def find_place(name):
    """Looks a town up once. Only the town's name is sent."""
    q = urllib.parse.urlencode({"name": db.text(name, 80, "Type a town or city."), "count": 1, "language": "en"})
    try:
        hits = json.loads(fetch("https://geocoding-api.open-meteo.com/v1/search?" + q)).get("results")
    except (OSError, ValueError, http.client.HTTPException):
        raise db.Bad("The weather service couldn't be reached. Try again in a minute.")
    if not hits:
        raise db.Bad("No town by that name. Check the spelling.")
    h = hits[0]
    return {"name": h["name"], "region": ", ".join(x for x in (h.get("admin1"), h.get("country")) if x and x != h["name"]),
            "lat": round(h["latitude"], 1), "lon": round(h["longitude"], 1)}


def refresh_weather(place):
    if not place:
        return _store(weather=None)
    q = urllib.parse.urlencode({
        "latitude": place["lat"], "longitude": place["lon"], "current": "temperature_2m,weather_code,is_day",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max", "timezone": "auto", "forecast_days": 1})
    try:
        r = json.loads(fetch("https://api.open-meteo.com/v1/forecast?" + q))
        c, d = r["current"], r["daily"]
        _store(weather={"at": time.time(), "kind": kind(c["weather_code"]), "day": bool(c["is_day"]),
                        "temp": round(c["temperature_2m"]), "high": round(d["temperature_2m_max"][0]),
                        "low": round(d["temperature_2m_min"][0]), "rain": d["precipitation_probability_max"][0] or 0,
                        "place": place["name"]})
    except (OSError, ValueError, KeyError, TypeError, IndexError, http.client.HTTPException):
        pass  # the old reading stays until it is three hours old


def kind(code):
    if code <= 1:
        return "clear"
    if code <= 3:
        return "cloud"
    if code <= 48:
        return "fog"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    return "storm" if code >= 95 else "rain"


def start():
    def loop():
        n = 0
        while True:
            try:
                refresh_calendar()
                if n % 3 == 0:
                    with db.connect() as con:
                        place = db.settings(con).get("place")
                    if place:
                        refresh_weather(place)
            except Exception as err:  # keep trying; never print the address
                print("  Calendar or weather check failed: %s" % type(err).__name__, flush=True)
            n += 1
            time.sleep(600)
    threading.Thread(target=loop, daemon=True).start()
