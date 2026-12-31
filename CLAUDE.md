# Yearly planner

A local-first planner: Python standard library server, SQLite, plain HTML/CSS/JS. No packages, no build step.

## Setting it up for someone
Use the `setup-planner` skill in `.claude/skills/`.

## Rules
- Never commit, print or upload anything in `data/`. It holds the person's private entries, `smtp.json` (their email password) and `calendar.json` (their secret calendar address). Never ask for either in chat: they type them into Customize.
- Keep it free of dependencies. The only outside requests allowed are the ones in `server/feeds.py`, and email. Each stays off until the person turns it on.
- Prefer the app's own settings to code edits: groups, activities, reminders and colours all live in Customize.
- Back up before changing the database schema: http://localhost:2027/api/export

## Map
| Where | What |
|---|---|
| `planner.py` | Command line, autostart |
| `server/presets.py` | Groups and activities a new planner starts with |
| `server/db.py` | Schema, validation, logging, timer, backup |
| `server/scoring.py` | Scores, streaks, nudges |
| `server/messages.py` | Email, desktop notifications, calendar file |
| `server/feeds.py` | Calendar reading and weather |
| `server/daily.py` | Quote, personal line, festival look |
| `server/quotes.json` | Built-in quotes. Only add ones you can source, out of copyright |
| `festivals.json` | Festival dates and colours. Moon-based dates need adding each year |
| `server/scheduler.py` | When reminders go out |
| `server/web.py` | Local server and API. Every change returns the full new state |
| `web/app.js` | All views, one function each in `views`. Views sit down the left, groups along the top (`area` is a group's own page). `landscape()` draws the scene behind the heading; `climb()` moves the figure as today gets done |
| `themes/*.json` | One theme per file |
| `project.json` | Public repository address, for the "Tell the maker" link |

## Themes
Copy a file in `themes/`. `motif` is candles, leaves, waves or none (drawn in `scenery()`; candles also means the castle scene, anything else the mountain); `heading` is fell, serif or sans; `meter` is hourglass or tube. Text must reach 4.5:1 contrast on its background. Group colours `--s1` to `--s8` in `styles.css` were checked for colour-blind safety in that order, so change them as a set.

## Checking changes
Run `python3 -m unittest discover tests`. To look at it with made-up data, leaving real data alone:
`PLANNER_DATA=/tmp/demo python3 tests/demo.py && PLANNER_DATA=/tmp/demo python3 planner.py --port 2099`
