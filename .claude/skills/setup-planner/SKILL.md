---
name: setup-planner
description: Set up, start or personalise this yearly planner for the person. Use when they ask to set up, install, run or launch the planner.
---
1. Check `python3 --version` is 3.8 or newer. If Python is missing, point them to https://www.python.org/downloads/ and stop.
2. If `data/planner.db` exists, the planner is already set up. Start it (step 4) and never reset it.
3. Ask in one go: their name, which theme (`python3 planner.py themes`), and which areas of life they want to track. If they want different areas from the ones in `server/presets.py`, edit that file before the first start: at most eight groups, colours 1 to 8 with no repeats. If they have no preference, keep the defaults.
4. Start it in the background: `python3 planner.py --name "NAME" --theme THEME`. Confirm http://localhost:2027 answers. If the port is taken, add `--port 2028`.
5. Tell them the address, that everything stays in the `data` folder, and that email reminders are set up under Customize, where they type the app password themselves.
6. Reminders need the planner running. On a Mac, offer `python3 planner.py autostart-on`, and run it only if they say yes.
