"""Posts every APPROVED video to the platforms ticked on the dashboard.

Usage: python -m vvapp.post
"""
import importlib
import tempfile
import traceback
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import db, settings
from .config import load_config
from .schedule import ET, STAMP, daily_limit, open_time, videos_on

MODULES = {
    "youtube": "vvapp.platforms.youtube",
    "tiktok": "vvapp.platforms.tiktok",
    "instagram": "vvapp.platforms.instagram",
    "facebook": "vvapp.platforms.facebook",
    "x": "vvapp.platforms.x_twitter",
}


def _download(url: str, path: str) -> str:
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    return path


def _claim_day(video: dict, script: dict, cfg: dict, limit: int) -> str:
    """Saves the day this video goes public, moving it to a later day if that one is full. It is saved before
    uploading and then counted again, so two jobs running at once can't both take the last place."""
    cat = next((c for c in cfg.get("categories") or [] if c["key"] == script.get("category")), {})
    for _ in range(10):
        script["publish_at"] = open_time(db.recent_videos(), dict(video, script=script), limit, cat.get("publish_et"))
        db.update_video(video["id"], {"status": "posting", "script": script})
        day = datetime.strptime(script["publish_at"], STAMP).replace(tzinfo=timezone.utc).astimezone(ET).date().isoformat()
        if videos_on(db.recent_videos(), day, video["id"]) < limit:
            print(f"  goes public {script['publish_at']} (at most {limit} a day)")
            return script["publish_at"]
    raise RuntimeError("Could not find a day with room for this video")


def _claim_today(platform: str, video_id: str, results: dict, limit: int) -> bool:
    """Takes one of today's places on a platform that can't schedule. Saved first, then counted (see _claim_day)."""
    results[platform] = {"sending": True, "error": "sending...", "at": datetime.now(timezone.utc).strftime(STAMP)}
    db.update_video(video_id, {"results": results})
    today = datetime.now(ET).date()
    sent = [((r.get("results") or {}).get(platform) or {}) for r in db.recent_videos() if r["id"] != video_id]
    return limit > sum(bool((s.get("ok") or s.get("sending")) and s.get("at")) and
               datetime.strptime(s["at"], STAMP).replace(tzinfo=timezone.utc).astimezone(ET).date() == today for s in sent)


def post_video(video: dict, cfg: dict, local_file: str | None = None) -> None:
    results = dict(video.get("results") or {})
    script = dict(video.get("script") or {})
    limit = daily_limit(cfg)
    if not (results.get("youtube") or {}).get("ok"):
        script["publish_at"] = _claim_day(video, script, cfg, limit)
    else:
        db.update_video(video["id"], {"status": "posting"})
    now = datetime.now(timezone.utc).strftime(STAMP)
    # platforms get publish_at only when it is still to come; otherwise the video goes public straight away
    video = dict(video, script=dict(script, publish_at=script.get("publish_at") if (script.get("publish_at") or "") > now else None))
    with tempfile.TemporaryDirectory() as tmp:
        local = local_file or _download(video["video_url"], str(Path(tmp) / "video.mp4"))
        for platform in video.get("platforms") or []:
            if results.get(platform, {}).get("ok"):
                continue  # already posted on an earlier run
            if platform != "youtube" and not _claim_today(platform, video["id"], results, limit):  # these post straight away
                results[platform] = {"ok": False, "error": f"Not sent: {limit} videos already went there today"}
                print(f"  {platform}: skipped, daily limit of {limit} reached")
                continue
            try:
                mod = importlib.import_module(MODULES[platform])
                results[platform] = dict(mod.post(video, local, cfg), at=datetime.now(timezone.utc).strftime(STAMP))
                print(f"  {platform}: OK {results[platform].get('url', '')}")
            except Exception as e:
                traceback.print_exc()
                results[platform] = {"ok": False, "error": str(e)[:500]}
                print(f"  {platform}: FAILED - {e}")

    all_ok = all(results.get(p, {}).get("ok") for p in video.get("platforms") or [])
    fields = {"results": results, "status": "posted" if all_ok else "failed"}
    if all_ok and cfg.get("cleanup_after_post", True) and video.get("video_path"):
        try:
            db.delete_file(video["video_path"])
            fields["video_url"] = None
        except Exception as e:
            print(f"  cleanup skipped: {e}")
    db.update_video(video["id"], fields)


def main():
    db.use_saved_keys()
    cfg = settings.load(load_config())
    videos = db.list_videos("approved")
    print(f"{len(videos)} approved video(s) to post")
    for v in videos:
        print(f"Posting: {v['title']}")
        post_video(v, cfg)


if __name__ == "__main__":
    main()
