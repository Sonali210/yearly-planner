"""Fills a throwaway planner with made-up entries: PLANNER_DATA=/tmp/demo python3 tests/demo.py"""
import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
if "PLANNER_DATA" not in os.environ:
    sys.exit("Set PLANNER_DATA to a throwaway folder first, so your own planner isn't touched.")
from server import db  # noqa: E402

random.seed(7)
db.init()
today = date.today()
start = today - timedelta(days=200)
with db.connect() as con:
    con.execute("UPDATE activities SET started_on=?", (start.isoformat(),))
    db.put_settings(con, {"name": "Demo", "welcomed": True, "year": today.year})
    acts = db.load(con)["activities"]
    for i in range(201):
        d = start + timedelta(days=i)
        for a in acts:
            if a["group_id"] == 6 and i > 196:
                continue
            if a["month_day"]:
                if d.day == min(a["month_day"], 28):
                    db.log(con, a["id"], d, 1 if a["kind"] == "check" else 240000 + i * 900)
                continue
            if a["days"] and d.weekday() not in a["days"] or random.random() > (a["per_week"] or 6) / 8 + i / 1500:
                continue
            v = {"check": 1, "minutes": round(a["target"] * random.uniform(.4, 1.2)),
                 "count": random.randint(3, 9), "limit": 1800,
                 "measure": round(random.gauss(1900, 150)) if a["unit"] == "kcal" else round(64 - i / 70 + random.gauss(0, .3), 1)}
            db.log(con, a["id"], d, v[a["kind"]])
        if i % 3 == 0:
            db.save_journal(con, d, {"mood": random.randint(2, 5), "fun": "Went to a pottery class", "win": "Finished a draft"})
    db.save_goal(con, dict(title="Publish 100 LinkedIn posts", group_id=1, year=today.year, target=100, unit="posts", activity_id=1))
    db.save_goal(con, dict(title="Launch my planner", group_id=4, year=today.year, quarter=4, why="I want to make things people use",
                           steps=[dict(text="Build it", done=True), dict(text="Publish the repository"), dict(text="Film the video")]))
    db.focus(con, dict(date=(today - timedelta(days=1)).isoformat(), text="Edit the vlog"))
    db.focus(con, dict(date=today.isoformat(), text="Finish the LinkedIn draft"))
    db.year_page(con, dict(year=today.year, word="Brave", why="Lighter mornings, braver work, more play."))
    db.save_goal(con, dict(title="Read 12 books", group_id=3, year=today.year, target=12, unit="books", progress=5))
    db.save_goal(con, dict(title="Walk 10,000 steps on 100 days", group_id=2, year=today.year, target=100, unit="days", progress=56))
