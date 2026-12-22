"""Decides which daily videos to make next, and when each goes public.

GitHub often starts scheduled jobs hours late, so videos are made ahead of time: every daily
series keeps its publish slots filled SLOTS_AHEAD days ahead, and YouTube releases each one on time.

`python -m vvapp.schedule` prints the series that need a video (used by generate.yml).
"""
import json
import os
import random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
MAX_A_DAY = 3                        # hard ceiling on videos per day; the admin page can only lower it
SLOTS_AHEAD = 2                      # days
MIN_LEAD = timedelta(minutes=60)     # time needed to make and upload a video
STAMP = "%Y-%m-%dT%H:%M:%SZ"


def upcoming_slots(cat: dict | None, now: datetime | None = None, count: int = SLOTS_AHEAD) -> list[str]:
    """This series' publish times from today to `count` days ahead, as UTC timestamps, leaving out any that is
    too close to make. Every series gets the same days, so late-evening ones have the same chance of a place."""
    slot = (cat or {}).get("publish_et")
    if not slot:
        return []
    now = (now or datetime.now(timezone.utc)).astimezone(ET)
    h, m = (int(x) for x in slot.split(":"))
    out = []
    for n in range(count + 1):
        day = now.date() + timedelta(days=n)
        when = datetime(day.year, day.month, day.day, h, m, tzinfo=ET).astimezone(timezone.utc)
        if when - now >= MIN_LEAD:
            out.append(when.strftime(STAMP))
    return out


def _et_day(stamp: str) -> str:
    return datetime.strptime(stamp, STAMP).replace(tzinfo=timezone.utc).astimezone(ET).date().isoformat()


def daily_limit(cfg: dict) -> int:
    """Most videos that may go out in one day (US Eastern). Never above MAX_A_DAY, whatever the settings say."""
    return max(1, min(MAX_A_DAY, int(cfg.get("daily_limit", MAX_A_DAY))))


def video_day(row: dict) -> str | None:
    """The day a video goes public, or None if it is not (going to be) on YouTube.
    Without YouTube, a video counts once it is out on any other platform."""
    results, script = row.get("results") or {}, row.get("script") or {}
    on_youtube = (results.get("youtube") or {}).get("ok") or "youtube" in (row.get("platforms") or ["youtube"])
    where = ["youtube"] if on_youtube else row["platforms"]
    if row.get("status") not in ("posting", "pending", "approved") and not any((results.get(p) or {}).get("ok") for p in where):
        return None
    if script.get("publish_at"):
        return _et_day(script["publish_at"])
    made = row.get("created_at")
    return datetime.fromisoformat(made.replace("Z", "+00:00")).astimezone(ET).date().isoformat() if made else None


def videos_on(rows: list[dict], day: str, without: str | None = None) -> int:
    return sum(video_day(r) == day for r in rows if not without or r.get("id") != without)


def plan(cats: list[dict], rows: list[dict], now: datetime | None = None, count: int = SLOTS_AHEAD,
         limit: int = MAX_A_DAY) -> dict[str, str]:
    """{series: publish time} for the daily videos to make now: at most one new video per series, never two
    of one series on a day, and never more than `limit` on a day. When there are more series than places,
    the ones that have waited longest go first."""
    days = {c["key"]: set() for c in cats}
    total = {}
    for r in rows:
        d = video_day(r)
        if d:
            total[d] = total.get(d, 0) + 1
            days.get((r.get("script") or {}).get("category"), set()).add(d)
    slots = {c["key"]: {_et_day(s): s for s in upcoming_slots(c, now, count)} for c in cats}
    out = {}
    for day in sorted({d for s in slots.values() for d in s}):
        waiting = [c for c in cats if c["key"] not in out and day in slots[c["key"]] and day not in days[c["key"]]]
        waiting.sort(key=lambda c: (max((d for d in days[c["key"]] if d < day), default=""), c["publish_et"]))
        for c in waiting[:max(0, min(limit, MAX_A_DAY) - total.get(day, 0))]:
            out[c["key"]] = slots[c["key"]][day]
    return out


def open_time(rows: list[dict], video: dict, limit: int, publish_et: str | None = None,
              now: datetime | None = None) -> str:
    """When this video may go public: at its own time (or now) if that day has room, otherwise on the next day
    that has room."""
    now = now or datetime.now(timezone.utc)
    want = (video.get("script") or {}).get("publish_at")
    if not want or want < (now + timedelta(minutes=15)).strftime(STAMP):  # no slot, or approved after its slot
        want = now.strftime(STAMP)
    if videos_on(rows, _et_day(want), video["id"]) < limit:
        return want
    h, m = (int(x) for x in (publish_et or "12:00").split(":"))
    day = datetime.strptime(want, STAMP).replace(tzinfo=timezone.utc).astimezone(ET).date()
    while True:
        day += timedelta(days=1)
        if videos_on(rows, day.isoformat(), video["id"]) < limit:
            return datetime(day.year, day.month, day.day, h, m, tzinfo=ET).astimezone(timezone.utc).strftime(STAMP)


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
    daily, slots = [c for c in cats if c.get("daily", True)], {}
    if ahead:
        if not cfg["paused"]:
            slots = plan([c for c in daily if c.get("publish_et")], db.recent_videos(), count=cfg.get("slots_ahead", SLOTS_AHEAD),
                         limit=daily_limit(cfg))
        keys = list(slots)
    elif choice in [c["key"] for c in cats]:
        keys = [choice]
    else:
        keys = [random.choice(daily or cats)["key"]]
    print("list=" + json.dumps(keys))
    print("slots=" + json.dumps(slots))
    print("any=" + ("yes" if keys else "no"))
    print("topic=" + topic)


if __name__ == "__main__":
    main()
