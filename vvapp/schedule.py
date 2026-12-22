"""Decides which daily videos to make next, and when each goes public.

GitHub often starts scheduled jobs hours late, so videos are made ahead of time: every daily
series keeps its next SLOTS_AHEAD publish slots filled, and YouTube releases each one on time.

`python -m vvapp.schedule` prints the series that need a video (used by generate.yml).
"""
import json
import os
import random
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


def _et_day(stamp: str) -> str:
    return datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc).astimezone(ET).date().isoformat()


def taken_days(rows: list[dict], key: str) -> set[str]:
    """Days (US Eastern) on which this series already has a video on YouTube, being uploaded or waiting for approval.
    Days, not times, so that changing a series' time never gives it two videos in one day."""
    out = set()
    for r in rows:
        script = r.get("script") or {}
        on_youtube = ((r.get("results") or {}).get("youtube") or {}).get("ok")
        if script.get("category") == key and script.get("publish_at") and (on_youtube or r.get("status") in ("posting", "pending", "approved")):
            out.add(_et_day(script["publish_at"]))
    return out


def next_free_slot(cat: dict, rows: list[dict], now: datetime | None = None,
                   count: int = SLOTS_AHEAD) -> str | None:
    taken = taken_days(rows, cat["key"])
    return next((s for s in upcoming_slots(cat, now, count) if _et_day(s) not in taken), None)


def pick(cats: list[dict], choice: str, scheduled: bool, rows: list[dict], now: datetime | None = None,
         count: int = SLOTS_AHEAD) -> list[str]:
    daily = [c for c in cats if c.get("daily", True)]
    if scheduled or choice in ("missing", "all"):
        return [c["key"] for c in daily if next_free_slot(c, rows, now, count)]
    if choice in [c["key"] for c in cats]:
        return [choice]
    return [random.choice(daily or cats)["key"]]


def main():
    from . import db, settings
    from .config import load_config
    base = load_config()
    db.set_setting("app_defaults", settings.defaults(base))  # the admin page is drawn from this
    cfg = settings.load(base)  # if this fails the job stops, so a pause is never ignored
    cats, topic = cfg["categories"], ""
    scheduled = os.environ.get("EVENT") == "schedule"
    choice = (os.environ.get("CHOICE") or "one").strip()
    if not scheduled:
        ask = settings.make_now(db.get_setting("make_now"), [c["key"] for c in cats])
        if ask and choice == "one":
            choice, topic = ask["key"], ask["topic"]
            db.set_setting("make_now", {})
    ahead = scheduled or choice in ("missing", "all")
    if ahead and cfg["paused"]:
        keys = []
    else:
        keys = pick(cats, choice, scheduled, db.recent_videos() if ahead else [], count=cfg.get("slots_ahead", SLOTS_AHEAD))
    print("list=" + json.dumps(keys))
    print("any=" + ("yes" if keys else "no"))
    print("ahead=" + ("yes" if ahead else "no"))
    print("topic=" + topic)


if __name__ == "__main__":
    main()
