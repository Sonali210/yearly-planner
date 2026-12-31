"""Run with: python3 -m unittest discover tests"""
import json
import mimetypes
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["PLANNER_DATA"] = tempfile.mkdtemp()
from server import daily, db, feeds, messages, scheduler, scoring, themes, web  # noqa: E402


def act(i, **k):
    return {**dict(id=i, group_id=1, name="A%d" % i, kind="check", target=1, days=list(range(7)), per_week=None,
                   started_on="2027-01-04", archived_on=None, hint="", unit="", remind_at=""), **k}


def world(acts, entries=None):
    return dict(groups=[dict(id=1, name="G", archived_on=None, nudge_after=3, nudge_text="")], activities=acts,
                entries=entries or {}, journal={}, settings={"name": ""})


class Scoring(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(scoring.entry_score("minutes", 15, 30), .5)
        self.assertEqual(scoring.entry_score("count", 9, 8), 1)
        self.assertEqual(scoring.entry_score("limit", 1800, 2000), 1)
        self.assertEqual(scoring.entry_score("limit", 2500, 2000), .5)
        self.assertEqual(scoring.entry_score("measure", 60, 0), 1)

    def test_times_per_week_only_due_when_days_run_out(self):
        s = scoring.compute(world([act(1, per_week=3)]), date(2027, 1, 10))
        self.assertEqual(sorted(s), ["2027-01-08", "2027-01-09", "2027-01-10"])

    def test_times_per_week_met_leaves_no_misses(self):
        e = {d: {1: dict(v=1, t=1, m=0)} for d in ("2027-01-04", "2027-01-05", "2027-01-06")}
        s = scoring.compute(world([act(1, per_week=3)], e), date(2027, 1, 10))
        self.assertTrue(all(v["all"] == 1 for v in s.values()))
        self.assertEqual(len(s), 3)

    def test_monthly(self):
        a = act(1, month_day=31, started_on="2027-02-01")
        self.assertEqual(sorted(scoring.compute(world([a]), date(2027, 3, 31))), ["2027-02-28", "2027-03-31"])
        early = {"2027-03-20": {1: dict(v=1, t=1, m=0)}}  # done ahead of time, so the 31st isn't a miss
        self.assertEqual(sorted(scoring.compute(world([a], early), date(2027, 3, 31))), ["2027-02-28", "2027-03-20"])

    def test_archiving_keeps_history(self):
        s = scoring.compute(world([act(1, archived_on="2027-01-06")]), date(2027, 1, 10))
        self.assertEqual(sorted(s), ["2027-01-04", "2027-01-05"])

    def test_neglected_group(self):
        d = world([act(1)], {"2027-01-04": {1: dict(v=1, t=1, m=0)}})
        for day, n in ((6, 0), (7, 1)):
            t = date(2027, 1, day)
            self.assertEqual(len(scoring.neglected(d, scoring.compute(d, t), t)), n)


    def test_gentle_day_has_no_misses(self):
        d = {**world([act(1)]), "gentle": ["2027-01-05"]}
        self.assertEqual(sorted(scoring.compute(d, date(2027, 1, 6))), ["2027-01-04", "2027-01-06"])

    def test_one_blank_day_keeps_the_streak(self):
        e = {"2027-01-%02d" % n: {1: dict(v=1, t=1, m=0)} for n in (4, 5, 8, 10)}
        self.assertEqual(scoring.streak(world([act(1)], e), date(2027, 1, 10)), 2)


ICS = """BEGIN:VCALENDAR
X-WR-TIMEZONE:Asia/Kolkata
BEGIN:VEVENT
UID:a
DTSTART;TZID=Asia/Kolkata:20270104T100000
DTEND;TZID=Asia/Kolkata:20270104T103000
RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20270120T182959Z
EXDATE;TZID=Asia/Kolkata:20270106T100000
SUMMARY:Stand-up\\, team
BEGIN:VALARM
SUMMARY:not this
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:a
RECURRENCE-ID;TZID=Asia/Kolkata:20270111T100000
DTSTART;TZID=Asia/Kolkata:20270111T150000
DTEND;TZID=Asia/Kolkata:20270111T153000
SUMMARY:Stand-up moved
END:VEVENT
BEGIN:VEVENT
UID:b
DTSTART:20270115T011000Z
DTEND:20270115T040000Z
SUMMARY:Flight to Delhi (6E
  2134)
LOCATION:Kempegowda Airport
END:VEVENT
BEGIN:VEVENT
UID:c
DTSTART;VALUE=DATE:20260126
DTEND;VALUE=DATE:20260127
RRULE:FREQ=YEARLY
SUMMARY:Birthday
END:VEVENT
BEGIN:VEVENT
UID:d
DTSTART;TZID=Asia/Kolkata:20261130T090000
RRULE:FREQ=MONTHLY;BYDAY=-1FR;COUNT=3
SUMMARY:Payday
END:VEVENT
BEGIN:VEVENT
UID:e
STATUS:CANCELLED
DTSTART:20270115T011000Z
SUMMARY:Gone
END:VEVENT
END:VCALENDAR
"""


class Calendar(unittest.TestCase):
    def setUp(self):
        if hasattr(time, "tzset"):
            os.environ["TZ"] = "Asia/Kolkata"
            time.tzset()
        elif time.timezone != -19800:  # Windows can't switch for one program, so GitHub sets the whole machine
            self.skipTest("set this computer's time zone to India to run the calendar tests")
        self.got = feeds.parse(ICS.replace("\n", "\r\n"), date(2027, 1, 1), date(2027, 2, 28))

    def tearDown(self):
        if hasattr(time, "tzset"):
            del os.environ["TZ"]
            time.tzset()

    def test_zones_described_by_the_calendar(self):
        """Without a list of time zones, as on Windows, the calendar's own description is used."""
        event = "BEGIN:VEVENT\nUID:%s\nSUMMARY:%s\nDTSTART;TZID=America/New_York:%s\nDTEND;TZID=America/New_York:%s\nEND:VEVENT\n"
        raw = """BEGIN:VCALENDAR
BEGIN:VTIMEZONE
TZID:America/New_York
BEGIN:DAYLIGHT
TZOFFSETFROM:-0500
TZOFFSETTO:-0400
DTSTART:19700308T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=2SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:-0400
TZOFFSETTO:-0500
DTSTART:19701101T020000
RRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=1SU
END:STANDARD
END:VTIMEZONE
""" + event % ("1", "Winter", "20270105T090000", "20270105T100000") + event % ("2", "Summer", "20270705T090000", "20270705T100000") + "END:VCALENDAR"
        known, feeds.ZoneInfo = feeds.ZoneInfo, None
        try:
            got = {e["title"]: e["start"] for e in feeds.parse(raw, date(2027, 1, 1), date(2027, 12, 31))}
        finally:
            feeds.ZoneInfo = known
        self.assertEqual(got, {"Winter": "2027-01-05T19:30", "Summer": "2027-07-05T18:30"})

    def starts(self, title):
        return [e["start"] for e in self.got if e["title"] == title]

    def test_repeats_exceptions_and_moves(self):
        self.assertEqual(self.starts("Stand-up, team"), ["2027-01-%02dT10:00" % d for d in (4, 13, 18, 20)])
        self.assertEqual(self.starts("Stand-up moved"), ["2027-01-11T15:00"])
        self.assertEqual(self.starts("Birthday"), ["2027-01-26T00:00"])
        self.assertEqual(self.starts("Payday"), ["2027-01-29T09:00", "2027-02-26T09:00"])
        self.assertEqual(self.starts("Gone"), [])

    def test_flight_reminders(self):
        f = next(e for e in self.got if e["flight"])
        self.assertEqual((f["title"], f["start"]), ("Flight to Delhi (6E 2134)", "2027-01-15T06:40"))
        self.assertEqual(sum(e["flight"] for e in self.got), 1)

        def kinds(*t):
            return [x[1].split(":")[0] for x in scheduler.upcoming(self.got, datetime(2027, 1, *t))]
        self.assertEqual(kinds(14, 18, 0), [])
        self.assertEqual(kinds(14, 19, 5), ["flight-eve"])
        self.assertEqual(kinds(15, 3, 0), ["flight-soon"])
        self.assertEqual(kinds(13, 9, 55), ["meeting"])


class Looks(unittest.TestCase):
    def test_festival_days(self):
        s = {"festivals": True, "festivals_off": []}
        for d, want in ((date(2027, 10, 29), "diwali"), (date(2028, 12, 25), "christmas"), (date(2027, 6, 9), None)):
            f = daily.festival(s, d)
            self.assertEqual(f and f["id"], want)
        self.assertIsNone(daily.festival({**s, "festivals_off": ["diwali"]}, date(2027, 10, 29)))

    def test_every_look_is_readable(self):
        def lum(h):
            v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
            return .2126 * r + .7152 * g + .0722 * b
        for t in themes.all_themes() + daily.festivals():
            c = t["colors"]
            for a, b in (("ink", "paper"), ("ink", "raised"), ("muted", "paper"), ("muted", "raised"), ("accent", "paper"),
                         ("accent", "raised"), ("on_accent", "accent"), ("page_ink", "page")):
                hi, lo = sorted((lum(c[a]), lum(c[b])), reverse=True)
                self.assertGreaterEqual((hi + .05) / (lo + .05), 4.5, "%s: %s on %s" % (t["name"], a, b))

    def test_quotes_do_not_repeat_early(self):
        q = [daily.quote({}, date(2027, 1, 1) + timedelta(days=i))["text"] for i in range(34)]
        self.assertEqual(len(set(q)), 34)


class Mail(socketserver.StreamRequestHandler):
    got = []

    def handle(self):
        self.wfile.write(b"220 hi\r\n")
        while True:
            line = self.rfile.readline()
            if not line:
                return
            if line[:4].upper() == b"DATA":
                self.wfile.write(b"354 go\r\n")
                body = b""
                while not body.endswith(b"\r\n.\r\n"):
                    body += self.rfile.readline()
                self.got.append(body)
            self.wfile.write(b"221 bye\r\n" if line[:4].upper() == b"QUIT" else b"250 ok\r\n")


class App(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init(year=date.today().year)  # a planner already in use
        cls.server = web.serve("127.0.0.1", 0, None)
        cls.url = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.mail = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Mail)
        cls.mail.daemon_threads = True
        threading.Thread(target=cls.mail.serve_forever, daemon=True).start()
        messages.desktop = lambda *a: True

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(), cls.server.server_close(), cls.mail.shutdown(), cls.mail.server_close()

    def call(self, path, body=None, headers=None, code=200):
        req = urllib.request.Request(self.url + path, None if body is None else json.dumps(body).encode(),
                                     headers or {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
            e.close()
        self.assertEqual(status, code, raw[:300])
        return json.loads(raw) if raw[:1] == b"{" else raw

    def aid(self, name):
        return next(a["id"] for a in self.call("/api/state")["activities"] if a["name"] == name)

    def test_log_clear_and_reject_future(self):
        a, t = self.aid("Water"), date.today().isoformat()
        s = self.call("/api/log", dict(activity_id=a, date=t, value=4))
        self.assertEqual(s["scores"][t]["a"][str(a)], .5)
        s = self.call("/api/log", dict(activity_id=a, date=t, value=None))
        self.assertNotIn(str(a), s["entries"].get(t, {}))
        self.call("/api/log", dict(activity_id=a, date="2099-01-01", value=1), code=400)
        self.call("/api/log", dict(activity_id=a, date=t, value="nan"), code=400)

    def test_timer_logs_minutes(self):
        a, t = self.aid("Read"), date.today().isoformat()
        self.call("/api/timer", dict(action="start", activity_id=a, minutes=20, date=t))
        self.call("/api/timer", dict(action="start", activity_id=a), code=400)
        with db.connect() as con:
            db._set_timer(con, {**db.timer(con), "elapsed": 600})
        s = self.call("/api/timer", dict(action="finish"))
        self.assertEqual(s["entries"][t][str(a)]["v"], 10)
        self.assertIsNone(s["timer"])

    def test_blocks_other_sites(self):
        self.call("/api/state", headers={"Host": "evil.example"}, code=403)
        self.call("/api/settings", {"name": "x"}, headers={"Content-Type": "text/plain"}, code=415)
        self.call("/../planner.py", code=404)
        self.call("/%2e%2e/data/planner.db", code=404)

    def test_backup_round_trip_and_bad_backup(self):
        blob = self.call("/api/export")
        before = self.call("/api/state")
        self.call("/api/import", {"app": "yearly-planner", "tables": {"groups": [{"id": 1}]}}, code=400)
        self.assertEqual(self.call("/api/state")["activities"], before["activities"])
        self.assertEqual(self.call("/api/import", blob)["activities"], before["activities"])

    def test_calendar_address_stays_private(self):
        real, feeds.fetch = feeds.fetch, lambda url: ICS
        try:
            self.call("/api/calendar", {"urls": ["http://x.test/a.ics"]}, code=400)
            s = self.call("/api/calendar", {"urls": ["https://x.test/secret-token.ics"]})
            self.assertEqual(s["calendar"]["count"], 1)
            self.assertNotIn("secret-token", json.dumps(s) + self.call("/api/export").__repr__())
            if os.name == "nt":
                who = subprocess.run(["icacls", str(db.DATA / "calendar.json")], stdout=subprocess.PIPE).stdout.decode("utf-8", "replace")
                who = [ln.lower() for ln in who.splitlines() if ":(" in ln]
                allowed = (os.environ["USERNAME"].lower(), "system", "administrators", "owner rights")
                self.assertTrue(any(allowed[0] in ln for ln in who), who)
                self.assertEqual([ln for ln in who if not ln.split(":(")[0].endswith(allowed)], [], "someone else can open it")
            else:
                self.assertEqual(oct((db.DATA / "calendar.json").stat().st_mode)[-3:], "600")
            self.assertEqual(self.call("/api/calendar", {"disconnect": True})["events"], [])
        finally:
            feeds.fetch = real

    def test_three_a_day(self):
        for n in range(3):
            s = self.call("/api/focus", dict(date="2027-02-01", text="Thing %d" % n))
        self.call("/api/focus", dict(date="2027-02-01", text="Too many"), code=400)
        first = s["focus"][0]["id"]
        self.assertTrue(self.call("/api/focus", dict(id=first, done=True))["focus"][0]["done"])
        self.assertEqual(self.call("/api/focus", dict(id=first, date="2027-02-02"))["focus"][0]["date"], "2027-02-02")

    def test_goal_steps_quarter_and_board(self):
        s = self.call("/api/goals/save", dict(title="Ship", year=2027, quarter=2, why="it helps",
                                              steps=[dict(text="Draft", done=True), dict(text="")]))
        self.assertEqual(s["goals"][-1]["steps"], [dict(text="Draft", done=True)])
        self.call("/api/board", dict(year=2027, jpeg="PHNjcmlwdD4="), code=400)
        b = self.call("/api/board", dict(year=2027, jpeg="/9j/4AAQ"))["board"][-1]
        self.assertEqual(self.call("/api/board/%d" % b["id"])[:3], b"\xff\xd8\xff")
        s = self.call("/api/review", dict(week="2027-01-06", worked="Mornings"))
        self.assertEqual(s["reviews"]["2027-01-04"]["worked"], "Mornings")

    def test_upgrades_an_older_planner(self):
        with db.connect() as con:
            for c in ("quarter", "why", "steps"):
                con.execute("ALTER TABLE goals DROP COLUMN " + c)
            con.execute("ALTER TABLE activities DROP COLUMN month_day")
        db.init()
        self.call("/api/goals/save", dict(title="Old planner", year=2027))
        self.assertEqual(self.call("/api/state")["activities"][0]["month_day"], None)

    def test_starts_on_the_first_of_january(self):
        kept, db.DATA = db.DATA, Path(tempfile.mkdtemp())
        try:
            year = date.today().year + 1
            db.init(year=year)
            with db.connect() as con:
                db.save_activity(con, dict(group_id=1, name="Late idea", days=[0]))
                data = db.load(con)
            self.assertEqual({a["started_on"] for a in data["activities"]}, {"%d-01-01" % year})
            eve, first = date(year - 1, 12, 31), date(year, 1, 1)
            self.assertEqual(scoring.compute(data, eve), {})
            self.assertEqual(scoring.nudges(data, {}, eve, 20), [])
            self.assertFalse(scoring.begun(data, eve))
            self.assertTrue(scoring.begun(data, first))
            self.assertEqual(list(scoring.compute(data, first)), [first.isoformat()])
        finally:
            db.DATA = kept

    def test_page_loads_whatever_the_computer_calls_js(self):
        mimetypes.add_type("text/plain", ".js")  # what some Windows computers have in their registry
        for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"), ("/styles.css", "text/css"), ("/icon.svg", "image/svg+xml")):
            with urllib.request.urlopen(self.url + path) as r:
                self.assertTrue(r.headers["Content-Type"].startswith(kind), path)

    def test_mistakes_get_an_answer(self):
        for path, body in (("/api/calendar", {"urls": ["https://exa mple.com/a.ics"]}), ("/api/calendar", {"urls": ["https://localhost:abc/a"]}),
                           ("/api/log", dict(activity_id=10 ** 30, date="2026-12-01", value=1)), ("/api/settings", {"notify": []}),
                           ("/api/log", dict(activity_id=1, date="0002-01-05", value=1))):
            self.assertIn(b"error", json.dumps(self.call(path, body, code=400)).encode())

    def test_second_planner_finds_the_first(self):
        with self.assertRaises(OSError):
            web.serve("127.0.0.1", self.server.server_address[1], None).server_close()

    def test_backup_keeps_my_themes(self):
        t = self.call("/api/state")["themes"][0]
        self.call("/api/themes/save", dict(name="Keep me", base=t["id"], mode="light", colors={}))
        saved = self.call("/api/export")
        self.call("/api/themes/remove", {"id": "my-keep-me"})
        s = self.call("/api/import", saved)
        self.assertIn("my-keep-me", [x["id"] for x in s["themes"]])
        self.call("/api/themes/remove", {"id": "my-keep-me"})
        self.call("/api/settings", {"theme": t["id"]})

    def test_custom_theme(self):
        t = self.call("/api/state")["themes"][0]
        s = self.call("/api/themes/save", dict(name="Rosy", base=t["id"], mode="light", colors={"accent": "#aa3366"}))
        self.assertEqual(s["settings"]["theme"], "my-rosy")
        self.call("/api/themes/save", dict(name="x", base=t["id"], mode="light", colors={"accent": "red;}"}), code=400)
        self.call("/api/themes/remove", {"id": "my-rosy"})

    def test_reminder_email_sent_once(self):
        self.call("/api/settings", {"email_to": "me@example.com"})
        s = self.call("/api/smtp", dict(host="127.0.0.1", port=self.mail.server_address[1], user="", password="hush"))
        self.assertNotIn("hush", json.dumps(s))
        with db.connect() as con:
            messages.save_smtp(dict(host="localhost", port=self.mail.server_address[1]))  # no sign-in for the fake server
        now = datetime.combine(date.today(), datetime.min.time()).replace(hour=8, minute=5)
        Mail.got.clear()
        scheduler.tick(now, "http://localhost")
        scheduler.tick(now + timedelta(minutes=1), "http://localhost")
        self.assertEqual(len(Mail.got), 1)
        self.assertIn(b"me@example.com", Mail.got[0])

    def test_every_message_and_calendar(self):
        with db.connect() as con:
            data = db.load(con)
        today = date.today() + timedelta(days=9)
        for t in themes.all_themes():
            for kind in ("morning", "night", "nudge", "weekly"):
                self.assertTrue(messages.compose(kind, data, scoring.compute(data, today), t, today, "http://x"), kind)
        ics = self.call("/api/calendar.ics").decode()
        self.assertEqual(ics.count("BEGIN:VEVENT"), ics.count("END:VEVENT"))


class Hosted(unittest.TestCase):
    def test_password_needed(self):
        db.init()
        s = web.serve("127.0.0.1", 0, "correct horse")
        threading.Thread(target=s.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d" % s.server_address[1]
        try:
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(url + "/api/state")
            self.assertEqual(e.exception.code, 401)
            e.exception.close()
            jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
            jar.open(url + "/login", b"password=correct+horse").close()
            with jar.open(url + "/api/state") as r:
                self.assertEqual(r.status, 200)
        finally:
            web.Handler.password = None
            s.shutdown(), s.server_close()


if __name__ == "__main__":
    unittest.main()
