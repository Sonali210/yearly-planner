#!/usr/bin/env python3
"""For the maker: who is finding and copying the repository.

    GITHUB_TOKEN=... python3 tools/repo_stats.py

GitHub only keeps 14 days of clone and view counts, so each run saves them to data/repo-stats.csv.
Run it at least every two weeks. The token needs read access to "Administration" on this one repository.
"""
import csv
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
repo = json.loads((ROOT / "project.json").read_text())["repo"].rstrip("/").replace("https://github.com/", "")
token = os.environ.get("GITHUB_TOKEN")
if not repo or not token:
    sys.exit("Set the repo address in project.json and GITHUB_TOKEN in your environment first.")


def get(path):
    req = urllib.request.Request("https://api.github.com/repos/%s%s" % (repo, path), headers={
        "Authorization": "Bearer " + token, "Accept": "application/vnd.github+json", "User-Agent": "yearly-planner"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit("GitHub answered %d for %s. Check the token's access." % (e.code, path or "the repository"))


info, clones, views = get(""), get("/traffic/clones"), get("/traffic/views")
path = ROOT / "data" / "repo-stats.csv"
path.parent.mkdir(exist_ok=True)
days = {}
if path.exists():
    with path.open() as f:
        days = {r["date"]: r for r in csv.DictReader(f)}
for kind, rows in (("clone", clones["clones"]), ("view", views["views"])):
    for r in rows:
        d = days.setdefault(r["timestamp"][:10], {"date": r["timestamp"][:10]})
        d[kind + "s"], d["unique_" + kind + "rs" if kind == "clone" else "unique_viewers"] = r["count"], r["uniques"]
with path.open("w", newline="") as f:
    w = csv.DictWriter(f, ["date", "clones", "unique_cloners", "views", "unique_viewers"], restval=0)
    w.writeheader()
    w.writerows(days[d] for d in sorted(days))

print("Stars %d, forks %d" % (info["stargazers_count"], info["forks_count"]))
print("Last 14 days: %d clones by %d cloners, %d views by %d viewers" % (
    clones["count"], clones["uniques"], views["count"], views["uniques"]))
for fork in get("/forks?per_page=100&sort=newest"):
    print("  forked by %s on %s" % (fork["owner"]["login"], fork["created_at"][:10]))
