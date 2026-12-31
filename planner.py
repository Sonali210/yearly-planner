#!/usr/bin/env python3
"""Yearly planner. Run `python3 planner.py --name "You"` and it opens in your browser. Nothing to install."""
import argparse
import os
import platform
import plistlib
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path

if sys.version_info < (3, 8):
    sys.exit("The planner needs Python 3.8 or newer. Get it from https://www.python.org/downloads/")

from server import db, feeds, scheduler, themes, web  # noqa: E402

LABEL = "local.yearly-planner"
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")


def autostart(on, port):
    if platform.system() != "Darwin":
        sys.exit("Autostart is set up for Macs only so far. See the README for Linux and Windows.")
    domain = "gui/%d" % os.getuid()
    subprocess.run(["launchctl", "bootout", domain + "/" + LABEL], capture_output=True)
    if not on:
        if PLIST.exists():
            PLIST.unlink()
        return print("Autostart is off.")
    db.DATA.mkdir(parents=True, exist_ok=True)
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    log = str(db.DATA / "planner.log")
    PLIST.write_bytes(plistlib.dumps({
        "Label": LABEL, "RunAtLoad": True, "KeepAlive": {"SuccessfulExit": False},
        "ProgramArguments": [sys.executable, str(Path(__file__).resolve()), "--no-open", "--port", str(port)],
        "EnvironmentVariables": {"PLANNER_DATA": str(db.DATA)},
        "StandardOutPath": log, "StandardErrorPath": log}))
    r = subprocess.run(["launchctl", "bootstrap", domain, str(PLIST)], capture_output=True, text=True)
    if r.returncode:
        sys.exit("Autostart failed: " + r.stderr.strip())
    print("Autostart is on. The planner now runs in the background at http://localhost:%d" % port)


def already_running(url):
    try:
        with urllib.request.urlopen(url + "/api/state", timeout=2) as r:
            return b'"scores"' in r.read()
    except OSError:
        return False


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # folder names the window can't show
    p = argparse.ArgumentParser(description="Your yearly planner, on your own computer.")
    p.add_argument("command", nargs="?", choices=["start", "autostart-on", "autostart-off", "themes"], default="start")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", 2027)))
    p.add_argument("--host", default=os.environ.get("PLANNER_HOST", "127.0.0.1"))
    p.add_argument("--name", help="what the planner should call you")
    p.add_argument("--theme", help="start with this theme (see: planner.py themes)")
    p.add_argument("--year", type=int, help="the year you are planning")
    p.add_argument("--no-open", action="store_true", help="don't open the browser")
    a = p.parse_args()
    ids = [t["id"] for t in themes.all_themes()]
    if a.command == "themes":
        return print("\n".join(ids))
    if a.theme and a.theme not in ids:
        sys.exit("No theme called %s. Choose from: %s" % (a.theme, ", ".join(ids)))
    if a.command.startswith("autostart"):
        return autostart(a.command.endswith("on"), a.port)

    local = a.host in ("127.0.0.1", "localhost", "::1")
    password = os.environ.get("PLANNER_PASSWORD") or None
    if not local and (not password or len(password) < 10):
        sys.exit("To run on the web, set PLANNER_PASSWORD to at least 10 characters so only you can open it.")
    url = os.environ.get("PLANNER_URL") or "http://localhost:%d" % a.port
    db.init(a.theme, a.year, a.name)
    try:
        server = web.serve(a.host, a.port, password)
    except OSError:
        if local and already_running(url):
            print("The planner is already running at " + url)
            return None if a.no_open else webbrowser.open(url)
        sys.exit("Port %d is in use. Try: python3 planner.py --port %d" % (a.port, a.port + 1))
    scheduler.start(url)
    feeds.start()
    print("Your planner is at %s\nYour data is in %s\nKeep this window open while you use it. Press Ctrl+C to stop." % (url, db.DATA), flush=True)
    if not a.no_open:
        threading.Timer(0.4, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nPlanner stopped.")


if __name__ == "__main__":
    main()
