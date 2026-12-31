"""What a brand-new planner starts with. Everything here can be edited in the app."""

EVERY = [0, 1, 2, 3, 4, 5, 6]
WEEKDAYS = [0, 1, 2, 3, 4]


def a(name, kind="check", target=1, unit="", days=None, per_week=None, month_day=None, timer=0, remind="", hint=""):
    return dict(name=name, kind=kind, target=target, unit=unit, days=days or EVERY,
                per_week=per_week, month_day=month_day, timer_minutes=timer, remind_at=remind, hint=hint)


GROUPS = [
    dict(name="Professional", color=1, nudge_after=4, nudge_text="",
         activities=[
             a("Publish on LinkedIn", per_week=3, timer=45, hint="One idea, one story, one takeaway"),
             a("Engage on LinkedIn", "minutes", 15, "min", WEEKDAYS, timer=15, hint="Reply, comment, connect"),
         ]),
    dict(name="Health", color=2, nudge_after=2, nudge_text="",
         activities=[
             a("Eat healthy", hint="Mostly home-cooked, mostly plants, whatever healthy means to you"),
             a("Calories", "measure", 0, "kcal", hint="Just log it, or set a target in Customize"),
             a("Weight", "measure", 0, "kg", [0], hint="Once a week is plenty"),
             a("Water", "count", 8, "glasses"),
             a("Move my body", "minutes", 30, "min", per_week=5, timer=30),
         ]),
    dict(name="Learning", color=8, nudge_after=4, nudge_text="",
         activities=[
             a("Learn something new", "minutes", 45, "min", WEEKDAYS, timer=45),
             a("Read", "minutes", 20, "min", timer=20),
         ]),
    dict(name="Personal", color=3, nudge_after=5, nudge_text="",
         activities=[
             a("Call someone I love", per_week=2),
         ]),
    dict(name="Creativity", color=4, nudge_after=5, nudge_text="",
         activities=[
             a("Write or film a vlog", "minutes", 60, "min", per_week=2, timer=60),
             a("Capture an idea", per_week=4, hint="A line in your notes counts"),
         ]),
    dict(name="Self-care", color=5, nudge_after=2,
         nudge_text="Block half an hour that belongs to nobody but you.",
         activities=[
             a("Time for myself", "minutes", 30, "min", timer=30, hint="No chores, no scrolling for work"),
             a("Pampering session", per_week=1, timer=60, hint="Bath, hair mask, nails, massage, a long skincare night"),
             a("Skincare"),
         ]),
    dict(name="Fun", color=6, nudge_after=4,
         nudge_text="Plan one thing this week just because it sounds fun.",
         activities=[
             a("Do something fun", per_week=2, hint="Write what it was in tonight's reflection"),
         ]),
    dict(name="Money", color=7, nudge_after=7, nudge_text="",
         activities=[
             a("Note what I spent", hint="Two minutes, no judgement"),
             a("Money check-in", per_week=1, timer=20, hint="Accounts, upcoming bills, anything odd"),
             a("Pay the bills", month_day=1),
             a("Put this month's money into investments", month_day=5, hint="Whatever you've already decided on"),
             a("Review my investments", month_day=25, timer=30),
             a("Total saved and invested", "measure", 0, "$", month_day=25, hint="One number a month draws the line"),
         ]),
]

SETTINGS = {
    "name": "", "theme": "wizard-scarlet", "year": 2027, "welcomed": False,
    "email_to": "",
    # festival looks (festivals.json), weather in the scenery, and the person's own quotes
    "festivals": True, "festivals_off": [], "weather_look": True, "place": None, "quotes": [],
    # channel switches and times for each kind of reminder
    "notify": {
        "morning": {"on": True, "time": "08:00", "email": True, "desktop": False},
        "night": {"on": True, "time": "21:30", "email": True, "desktop": True},
        "weekly": {"on": True, "time": "19:00", "email": True, "desktop": False},
        "nudge": {"on": True, "time": "17:00", "email": True, "desktop": True},
        "meeting": {"on": True, "email": False, "desktop": True},
        "flight": {"on": True, "email": True, "desktop": True},
        "activity": {"on": True, "email": False, "desktop": True},
    },
}
