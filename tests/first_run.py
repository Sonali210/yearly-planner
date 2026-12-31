"""Starts a brand-new planner the way a person would, opens it in a real browser, then starts it a second time.

python3 tests/first_run.py            uses Chrome or Edge if it finds one
python3 tests/first_run.py --browser  fails if there is no browser to test with
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BROWSERS = ["google-chrome", "chromium", "chromium-browser", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what, flush=True)
    if not ok:
        sys.exit(1)


def browse(browser, url, profile):
    """The page as the browser sees it once the app has run."""
    cmd = [browser, "--headless=new", "--disable-gpu", "--no-first-run", "--user-data-dir=" + profile, "--virtual-time-budget=8000", "--dump-dom", url]
    if sys.platform.startswith("linux"):
        cmd.insert(1, "--no-sandbox")
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=90).stdout.decode("utf-8", "replace")


def main():
    folder = tempfile.mkdtemp(prefix="planner test ")  # a space, like many real folder names
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = "http://localhost:%d" % port
    cmd = [sys.executable, str(ROOT / "planner.py"), "--name", "Zoë", "--port", str(port), "--no-open"]
    env = {**os.environ, "PLANNER_DATA": os.path.join(folder, "data")}
    planner = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        state = None
        for _ in range(60):
            try:
                with urllib.request.urlopen(url + "/api/state", timeout=5) as r:
                    state = json.load(r)
                break
            except OSError:
                time.sleep(.5)
        check(state, "starts and answers")
        check(state["settings"]["name"] == "Zoë", "knows the name from the command")
        check(not state["entries"] and not state["goals"] and state["calendar"]["count"] == 0, "starts empty")
        again = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        check(again.returncode == 0 and b"already running" in again.stdout, "a second start finds the first")
        browser = next((b for b in BROWSERS if shutil.which(b) or os.path.exists(b)), None)
        if browser:
            page = browse(browser, url + "/#today", os.path.join(folder, "profile"))
            state["settings"]["year"] > int(state["today"][:4]) and check("starts tomorrow" in page or "starts in" in page, "opens on 1 January when set up early")
            check("Welcome to your" in page and "Quote of the day" in page and "Zoë" in page, "the page opens in a browser")
            for view, words in (("week", "Look back, then ahead"), ("month", "By group"), ("year", "Each group across the year"),
                                ("goals", "Add a goal"), ("board", "Add pictures"), ("dashboard", "Week by week"),
                                ("customize", "Make it yours"), ("area-1", "Add an activity")):
                check(words in browse(browser, "%s/?%s#%s" % (url, view, view), os.path.join(folder, "profile")), view + " page opens")
        else:
            check("--browser" not in sys.argv, "no browser found, so the page wasn't checked")
    finally:
        planner.terminate()
        planner.wait(20)
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    main()
