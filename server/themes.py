"""Themes are JSON files. Built-in ones are in themes/, ones made in the app are in data/themes/."""
import json
import re

from . import db

COLORS = ("page", "page_ink", "paper", "raised", "ink", "muted", "line", "accent", "on_accent")
WORDS = ("morning", "night", "nudge", "weekly", "signoff", "praise")


def colors_ok(c):
    return isinstance(c, dict) and all(re.fullmatch(r"#[0-9a-fA-F]{6}", str(c.get(k, ""))) for k in COLORS)


def valid(t):
    return (isinstance(t, dict) and re.fullmatch(r"[a-z0-9-]{1,40}", str(t.get("id", "")))
            and t.get("mode") in ("light", "dark") and str(t.get("name", "")).strip()
            and colors_ok(t.get("colors"))
            and all(isinstance(t.get("words", {}).get(k), str) for k in WORDS))


def all_themes():
    out = []
    for folder, custom in ((db.ROOT / "themes", False), (db.DATA / "themes", True)):
        for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            try:
                t = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if valid(t):
                out.append({**t, "custom": custom})
    return sorted(out, key=lambda t: (t["custom"], t.get("order", 99), t["name"]))


def get(theme_id):
    themes = all_themes()
    return next((t for t in themes if t["id"] == theme_id), themes[0])


def save(t):
    base = get(t.get("base"))
    name = db.text(t.get("name"), 40, "Name your theme.")
    slug = "my-" + (re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "theme")
    new = {**base, "id": slug, "name": name, "mode": t.get("mode"), "colors": {**base["colors"], **t.get("colors", {})}}
    new.pop("custom", None)
    if not valid(new):
        raise db.Bad("Those colours aren't valid.")
    folder = db.DATA / "themes"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (slug + ".json")).write_text(json.dumps(new, indent=2), encoding="utf-8")
    return slug


def custom():
    """Themes made in the app, for the backup."""
    return [{k: v for k, v in t.items() if k != "custom"} for t in all_themes() if t["custom"]]


def restore(saved):
    for t in saved if isinstance(saved, list) else []:
        if valid(t) and re.fullmatch(r"my-[a-z0-9-]{1,37}", t["id"]):
            folder = db.DATA / "themes"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / (t["id"] + ".json")).write_text(json.dumps(t, indent=2), encoding="utf-8")


def delete(theme_id):
    if re.fullmatch(r"my-[a-z0-9-]{1,37}", str(theme_id)):
        f = db.DATA / "themes" / (theme_id + ".json")
        if f.exists():
            f.unlink()
