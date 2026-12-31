# Yearly planner

[![Tests](https://github.com/Sonali210/yearly-planner/actions/workflows/tests.yml/badge.svg)](https://github.com/Sonali210/yearly-planner/actions/workflows/tests.yml)

A planner for the whole year that lives on your own computer. Set goals, time your sessions, log each night, and watch heatmaps fill in for every part of your life. It nudges you when one part goes quiet, self-care included.

There is no account and no tracking. Everything you write stays in the `data` folder. The planner contacts the internet only for things you turn on: your own calendar, the weather for your town (open-meteo.com), and email reminders through your own mailbox.

![The home page: a castle scene, daily quote and habit cards](docs/home.png)

## Start it

You need [Python](https://www.python.org/downloads/) 3.8 or newer and Git. Put your own name in and run:

```sh
git clone https://github.com/Sonali210/yearly-planner && cd yearly-planner && python3 planner.py --name "Your name"
```

On Windows, open PowerShell and run:

```powershell
git clone https://github.com/Sonali210/yearly-planner; cd yearly-planner; py planner.py --name "Your name"
```

Your planner opens at http://localhost:2027. Keep that window open while you use it: closing it stops the planner, and your entries are safe either way.

Want your own version to change and keep? Press **Fork** on GitHub first, then use your username in place of `Sonali210`.

**Every day after that**, run `python3 planner.py` (`py planner.py` on Windows) in the same folder. It remembers you, turns to the new day by itself, and saves everything in a small database at `data/planner.db` on your computer. That folder is never part of Git, so pushing your fork doesn't share your entries. On a Mac, `python3 planner.py autostart-on` starts it for you at every login.

Prefer [Claude Code](https://claude.com/claude-code) to do it?

```sh
claude "Clone https://github.com/Sonali210/yearly-planner into ~/yearly-planner, read its CLAUDE.md, and set up my planner"
```

| | |
|---|---|
| ![A Health page with a water glass and goals](docs/area.png) | ![The month as a heatmap](docs/month.png) |

Start in a different theme with `python3 planner.py --theme garden`. `python3 planner.py themes` lists them all.

## Make it yours

Use **Customize** in the planner to change themes, groups, activities, timers and reminders. For anything bigger, open the folder in Claude Code and ask, for example: "add a theme that looks like a rainy bookshop" or "add a page for the books I've read".

A theme is one JSON file. Copy any file in `themes/`, change its `id`, and it appears in Customize.

## A light routine

- **Morning:** pick up to three things that matter.
- **During the day:** type `read 20` or `water 3` into Quick log.
- **Night:** mood, one good thing, and the first thing for tomorrow.
- **Weekend:** three questions at the bottom of Week.
- **Any time:** Goals holds your word of the year and goals by year, quarter or month. Vision board holds your pictures.

## Calendar, weather and festivals

All three are in **Customize**.

- **Calendar:** paste your Google Calendar "Secret address in iCal format". Meetings and flights appear on Today, Week and Month, and flights get a reminder the evening before and four hours ahead. It is read-only. On a work account, an administrator may have hidden the address. Google Tasks are not part of it.
- **Weather:** type your town. Rain, snow, sun and fog appear in the scenery. The data is from [Open-Meteo](https://open-meteo.com/) under CC BY 4.0, and is free for non-commercial use.
- **Festivals:** the look changes for the day. Dates are in `festivals.json`. The ones that follow the moon are filled in for 2027 only, and can differ by a day where you live.

## Reminders

| Way | What it needs |
|---|---|
| Desktop | The planner running on a Mac or Linux computer that is awake |
| Email | The same, plus your mailbox details in Customize. Gmail needs an app password |
| Phone calendar | Import the calendar file from Customize. Works even when the computer is off |

On a Mac, `python3 planner.py autostart-on` keeps the planner running in the background after every login, and `autostart-off` undoes it. On Linux or Windows, add `python3 planner.py --no-open` to your startup programs.

## How scores work

- A day's score is the average of everything planned for that day, plus anything extra you logged.
- "3 times a week" activities only count as missed when too few days are left in the week to fit them in.
- Today counts once you log something.
- On a gentle day nothing counts as missed and nudges stay quiet.
- One blank day doesn't break your logging streak. Two in a row do.
- Archiving an activity keeps its history.

## Put it on the web

The `Dockerfile` runs your own private copy on any host that supports containers and a persistent disk. Mount the disk at `/app/data` and set:

- `PLANNER_PASSWORD`: at least 10 characters. It refuses to start on the web without one.
- `PLANNER_URL`: the address, used for links in emails.
- `TZ`: your time zone, such as `Asia/Kolkata`, so reminders arrive on time.

Use HTTPS. One copy is for one person.

## Update

`git pull`. Your `data` folder is never touched by updates. Download a backup from Customize first. It holds your entries, settings and any themes you made, but not your email password or calendar address.

## Tests

`python3 -m unittest discover tests` checks the planner's logic. `python3 tests/first_run.py` starts a brand-new planner the way a person would and opens it in a real browser. GitHub runs both on Windows, Mac and Linux for every change.

The heading font is IM Fell English by Igino Marini, under the Open Font License in `web/fonts/OFL.txt`.

## Licence

Made by [Sonali](https://github.com/Sonali210). Free to use, change and share under the [MIT licence](LICENSE).
