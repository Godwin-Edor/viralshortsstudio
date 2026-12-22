"""Decides which daily videos to make next, and when each goes public.

GitHub often starts scheduled jobs hours late, so videos are made ahead of time: every daily
series keeps its next SLOTS_AHEAD publish slots filled, and YouTube releases each one on time.

`python -m vvapp.schedule` prints the series that need a video (used by generate.yml).
"""
import json
import os
import random
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
SLOTS_AHEAD = 2                      # today's/tomorrow's slot plus one spare day
MIN_LEAD = timedelta(minutes=60)     # time needed to make and upload a video
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def upcoming_slots(cat: dict | None, now: datetime | None = None, count: int = SLOTS_AHEAD) -> list[str]:
    """The next `count` publish times of a series, as UTC timestamps."""
    slot = (cat or {}).get("publish_et")
    if not slot:
        return []
    now = (now or datetime.now(timezone.utc)).astimezone(ET)
    h, m = (int(x) for x in slot.split(":"))
    out, day = [], now.date()
    while len(out) < count:
        when = datetime(day.year, day.month, day.day, h, m, tzinfo=ET).astimezone(timezone.utc)
        if when - now >= MIN_LEAD:
            out.append(when.strftime(STAMP))
        day += timedelta(days=1)
    return out


def apply_plan(cats: list[dict], plan: dict | None) -> list[dict]:
    """config.yaml's series with the dashboard's choices (on/off and time) on top."""
    chosen = (plan or {}).get("series") or {}
    out = []
    for c in cats:
        c, p = dict(c), chosen.get(c["key"]) or {}
        if isinstance(p.get("on"), bool):
            c["daily"] = p["on"]
        if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(p.get("time") or "")):
            c["publish_et"] = p["time"]
        out.append(c)
    return out


def catalog(cats: list[dict]) -> list[dict]:
    """What the dashboard needs to show the controls."""
    return [{"key": c["key"], "series": c["series"], "on": c.get("daily", True), "time": c.get("publish_et", ""),
             "ai_video": c.get("type") == "ai_video"} for c in cats]


def _et_day(stamp: str) -> str:
    return datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc).astimezone(ET).date().isoformat()


def taken_days(rows: list[dict], key: str) -> set[str]:
    """Days (US Eastern) on which this series already has a video on YouTube, or being uploaded.
    Days, not times, so that changing a series' time never gives it two videos in one day."""
    out = set()
    for r in rows:
        script = r.get("script") or {}
        on_youtube = ((r.get("results") or {}).get("youtube") or {}).get("ok")
        if script.get("category") == key and script.get("publish_at") and (on_youtube or r.get("status") == "posting"):
            out.add(_et_day(script["publish_at"]))
    return out


def next_free_slot(cat: dict, rows: list[dict], now: datetime | None = None) -> str | None:
    taken = taken_days(rows, cat["key"])
    return next((s for s in upcoming_slots(cat, now) if _et_day(s) not in taken), None)


def pick(cats: list[dict], choice: str, scheduled: bool, rows: list[dict], now: datetime | None = None) -> list[str]:
    daily = [c for c in cats if c.get("daily", True)]
    if scheduled or choice in ("missing", "all"):
        return [c["key"] for c in daily if next_free_slot(c, rows, now)]
    if choice in [c["key"] for c in cats]:
        return [choice]
    return [random.choice(daily or cats)["key"]]


def main():
    from . import db
    from .config import load_config
    scheduled = os.environ.get("EVENT") == "schedule"
    choice = (os.environ.get("CHOICE") or "one").strip()
    ahead = scheduled or choice in ("missing", "all")
    base = load_config().get("categories") or []
    db.set_setting("series_catalog", json.dumps(catalog(base)))  # the dashboard builds its controls from this
    # If these checks fail the job stops: guessing could ignore a pause or fill the same day twice.
    plan = db.posting_plan()
    if ahead and plan.get("paused"):
        keys = []
    else:
        keys = pick(apply_plan(base, plan), choice, scheduled, db.recent_videos() if ahead else [])
    print("list=" + json.dumps(keys))
    print("any=" + ("yes" if keys else "no"))
    print("ahead=" + ("yes" if ahead else "no"))


if __name__ == "__main__":
    main()
