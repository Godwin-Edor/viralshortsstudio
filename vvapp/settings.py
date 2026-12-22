"""The admin page's settings, laid over config.yaml.

The page saves one JSON object in Supabase app_settings ("admin_settings"):
  {"paused": bool, "settings": {name: value}, "series": {key: {...}}}
Anything missing or out of range is ignored, so config.yaml stays the safe default.
The family-friendly rules in script_writer.py are not a setting on purpose.
"""
import re
from datetime import datetime, timezone

PLATFORMS = ["youtube", "tiktok", "instagram", "facebook"]
SERIES_TEXT = {"series": 60, "niche": 600, "format": 1200, "hashtag": 40}

# name: (where it lives in config, check). A number check is (low, high, whole number?).
NUMBERS = {
    "target_seconds": (15, 60, True), "seconds_per_shot": (1.5, 6, False), "ai_people_per_video": (0, 5, True),
    "music_volume": (0, 0.5, False), "min_hook_score": (1, 10, True), "min_fun_score": (1, 10, True),
    "review_rewrites": (0, 4, True), "slots_ahead": (1, 3, True), "daily_limit": (2, 3, True), "voice_speed": (-20, 50, True),
    "caption_size": (60, 160, True), "caption_words": (1, 5, True), "caption_height": (200, 1200, True),
}
FLAGS = ["auto_post", "check_footage"]
TEXTS = {"audience": 300, "house_rules": 1500}
CAPTION = {"caption_size": "size", "caption_words": "words_per_line", "caption_height": "position_from_bottom"}


def _text(v, limit: int) -> str:
    return v.strip()[:limit] if isinstance(v, str) else ""


def _number(name: str, v):
    low, high, whole = NUMBERS[name]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        return None
    return int(v) if whole else float(v)


def current(cfg: dict) -> dict:
    """The value of every setting in this config, in the admin page's format."""
    cap = cfg.get("captions") or {}
    out = {n: cfg.get(n) for n in NUMBERS if n in cfg}
    out.update({n: cap.get(c) for n, c in CAPTION.items()})
    out["slots_ahead"] = cfg.get("slots_ahead", 2)
    out["daily_limit"] = cfg.get("daily_limit", 3)
    out["voice_speed"] = int(str(cfg.get("voice_rate", "+0%")).rstrip("%"))
    out["voice"] = cfg["voice"]
    out["caption_color"] = cap.get("highlight_color", "00E5FF")
    out.update({n: bool(cfg.get(n)) for n in FLAGS})
    out.update({n: cfg.get(n, "") for n in TEXTS})
    out["platforms"] = list(cfg.get("auto_platforms") or [])
    return out


def defaults(cfg: dict) -> dict:
    """What the admin page needs to draw itself."""
    return {"settings": current(cfg), "series": [
        {"key": c["key"], "on": c.get("daily", True), "time": c.get("publish_et", ""), "ai_video": c.get("type") == "ai_video",
         **{k: c.get(k, "") for k in SERIES_TEXT}} for c in cfg.get("categories") or []]}


def _apply_series(cat: dict, p: dict) -> dict:
    cat = dict(cat)
    if isinstance(p.get("on"), bool):
        cat["daily"] = p["on"]
    if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(p.get("time") or "")):
        cat["publish_et"] = p["time"]
    for k, limit in SERIES_TEXT.items():
        v = _text(p.get(k), limit)
        if k == "hashtag":
            v = re.sub(r"[^\w]", "", v)
        if v:
            cat[k] = v
    if isinstance(p.get("topics"), list):
        cat["topics"] = [t for t in (_text(x, 300) for x in p["topics"][:200]) if t]
    return cat


def apply(cfg: dict, admin: dict | None) -> dict:
    """config.yaml with the admin page's choices on top."""
    admin = admin or {}
    cfg = dict(cfg, captions=dict(cfg.get("captions") or {}))
    s = admin.get("settings") or {}
    for n in NUMBERS:
        v = _number(n, s.get(n))
        if v is None:
            continue
        if n in CAPTION:
            cfg["captions"][CAPTION[n]] = v
        elif n == "voice_speed":
            cfg["voice_rate"] = f"{v:+d}%"
        else:
            cfg[n] = v
    for n in FLAGS:
        if isinstance(s.get(n), bool):
            cfg[n] = s[n]
    for n, limit in TEXTS.items():
        if isinstance(s.get(n), str) and (_text(s[n], limit) or n == "house_rules"):
            cfg[n] = _text(s[n], limit)
    if re.fullmatch(r"[a-z]{2,3}-[A-Z]{2}-[A-Za-z]+Neural", str(s.get("voice") or "")):
        cfg["voice"] = s["voice"]
    if re.fullmatch(r"[0-9A-Fa-f]{6}", str(s.get("caption_color") or "")):
        cfg["captions"]["highlight_color"] = s["caption_color"].upper()
    if isinstance(s.get("platforms"), list) and any(p in PLATFORMS for p in s["platforms"]):
        cfg["auto_platforms"] = cfg["platforms_default"] = [p for p in PLATFORMS if p in s["platforms"]]

    series = admin.get("series") or {}
    known = [c["key"] for c in cfg.get("categories") or []]
    cats = [_apply_series(c, series.get(c["key"]) or {}) for c in cfg.get("categories") or []]
    for key, p in series.items():  # series added on the admin page
        if key in known or not re.fullmatch(r"own_[a-z0-9]{1,30}", key):
            continue
        c = _apply_series({"key": key, "youtube_category": "24", "daily": False, "hashtag": "facts"}, p)
        if c.get("series") and c.get("niche"):
            c.setdefault("format", "A gripping short story-style explainer with a twist at the end.")
            cats.append(c)
    cfg["categories"] = cats
    return cfg


def make_now(raw: dict | None, keys: list[str], now: datetime | None = None) -> dict | None:
    """The page's "make a video now" request, if it is valid and less than two hours old."""
    try:
        at = datetime.fromisoformat(str(raw["at"]).replace("Z", "+00:00"))
        age = ((now or datetime.now(timezone.utc)) - at).total_seconds()
    except (TypeError, KeyError, ValueError):
        return None
    if not -300 <= age <= 7200 or raw.get("key") not in keys + ["missing"]:
        return None
    return {"key": raw["key"], "topic": " ".join(_text(raw.get("topic"), 300).split())}


def load(cfg: dict | None = None) -> dict:
    """config.yaml plus the saved admin settings. Raises if they can't be read, so that a
    pause or "ask me first" is never ignored by accident."""
    from . import db
    from .config import load_config
    admin = db.get_setting("admin_settings") or {}
    return dict(apply(cfg or load_config(), admin), paused=bool(admin.get("paused")))
