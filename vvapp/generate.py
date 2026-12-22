"""Makes new videos and puts them in the approval queue.

Usage:
  python -m vvapp.generate               # makes `videos_per_run` videos (uses all APIs)
  python -m vvapp.generate --count 2
  python -m vvapp.generate --topic "Why the sky is blue"
  python -m vvapp.generate --category history   # one video from that category (see config.yaml)
  python -m vvapp.generate --offline     # test render only: no API keys, no upload
"""
import argparse
import math
import os
import random

import requests
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import settings
from .captions import build_ass
from .config import ROOT, load_config
from .render import color_shot, concat_audio, concat_shots, final_render, make_shot
from .schedule import next_free_slot

OUT_DIR = ROOT / "out"


def _next_topic_from_file(cfg: dict, used: list[str]) -> str | None:
    path = ROOT / cfg.get("topics_file", "topics.txt")
    if not path.exists():
        return None
    used_lower = {u.lower().strip() for u in used}
    for line in path.read_text(encoding="utf-8").splitlines():
        t = line.strip()
        if t and not t.startswith("#") and t.lower() not in used_lower:
            return t
    return None


def run_ffmpeg_vertical(src: str, out: str) -> str:
    """AI clip -> 1080x1920 H.264 with its own (loudness-normalised) sound."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src,
                    "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", out],
                   check=True)
    return out


def get_category(cfg: dict, key: str | None) -> dict | None:
    cats = cfg.get("categories") or []
    if not key or not cats:
        return None
    for c in cats:
        if c["key"] == key:
            return c
    raise SystemExit(f"Unknown category '{key}'. Choose one of: {', '.join(c['key'] for c in cats)}")


def publish_time(cat: dict | None, count: int = 2) -> str | None:
    """The series' next free publish slot (UTC) in the daily run. None = publish straight away
    (the dashboard's "+ New video" button)."""
    if os.environ.get("SCHEDULE_AHEAD") != "yes" or not (cat or {}).get("publish_et"):
        return None
    from . import db
    slot = next_free_slot(cat, db.recent_videos(), count=count)
    if not slot:
        raise RuntimeError(f"Every upcoming slot of '{cat['key']}' is already filled")
    return slot


def _pick_music(cfg: dict) -> str | None:
    d = ROOT / cfg.get("music_dir", "music")
    tracks = list(d.glob("*.mp3")) if d.exists() else []
    if tracks:
        return str(random.choice(tracks))
    urls = list(cfg.get("music_urls") or [])  # royalty-free Pixabay tracks, downloaded when needed
    random.shuffle(urls)
    for url in urls:
        try:
            r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
            if r.ok and len(r.content) > 50_000:
                d.mkdir(parents=True, exist_ok=True)
                f = d / url.rsplit("/", 1)[-1]
                f.write_bytes(r.content)
                print(f"Music: {f.name}")
                return str(f)
        except Exception as e:
            print(f"Music download failed: {e}")
    return None


def _offline_script(topic: str) -> dict:
    return {
        "topic": topic,
        "title": "Offline test video",
        "hook_text": "This metal melts in your hand",
        "scenes": [
            {"text": "This metal melts in the palm of your hand.", "footage": ["metal"]},
            {"text": "It is called gallium, and it melts at about thirty degrees Celsius.", "footage": ["lab"]},
            {"text": "Your body is warmer than that, so it turns into a shiny liquid.", "footage": ["hand"]},
            {"text": "Would you hold it? Tell me in the comments.", "footage": ["question"]},
        ],
        "caption": "Test caption",
        "hashtags": ["science", "chemistry"],
        "fact_check": "Gallium melting point is 29.76 C.",
    }


def _offline_voice(text: str, out_path: str) -> tuple[list[dict], float]:
    tokens = text.split()
    duration = max(1.5, len(tokens) * 0.36)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=220:duration={duration}",
         "-af", "volume=0.05", out_path],
        check=True,
    )
    step = duration / len(tokens)
    return [{"word": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(tokens)], duration


def make_video(cfg: dict, topic: str | None = None, offline: bool = False, cat: dict | None = None) -> dict:
    work = Path(tempfile.mkdtemp(prefix="vv_"))
    try:
        # 1) topic + script
        if offline:
            script = _offline_script(topic or "Gallium")
        else:
            from . import db
            from .script_writer import pick_topic, write_and_review
            past = db.recent_topics()
            from_file = None if (cat and not cat.get("use_topics_file")) else _next_topic_from_file(cfg, past)
            used = {p.lower().strip() for p in past}
            own = next((t for t in (cat or {}).get("topics") or [] if t.lower() not in used), None)
            topic = topic or own or from_file or pick_topic(cfg, past, cat)
            print(f"Category: {(cat or {}).get('series', '-')}  Topic: {topic}")
            script, review = write_and_review(cfg, topic, cat, db.recent_titles())
            script["topic"] = topic  # keep the exact topic text so topics.txt items are not reused
            script["review"] = review
            if cat:
                script["category"], script["series"] = cat["key"], cat["series"]
                script["youtube_category"] = cat.get("youtube_category")
            if not review.get("approve"):
                # the AI reviewer would not pass it: record why, make nothing, post nothing
                reason = "; ".join(review.get("problems") or []) or "did not pass the AI review"
                db.insert_video({
                    "topic": topic, "title": (script.get("title") or topic)[:95],
                    "caption": script.get("caption", ""), "hashtags": script.get("hashtags", []),
                    "script": script, "platforms": [], "status": "rejected",
                    "results": {"review": {"ok": False, "error": f"AI review rejected it: {reason}"}},
                })
                print(f"Rejected by AI review: {reason}")
                return {"status": "rejected", "topic": topic}

        # 2) voiceover per scene, collect word timings on one timeline
        audio_parts, all_words, scene_lengths = [], [], []
        offset = 0.0
        for i, scene in enumerate(script["scenes"]):
            mp3 = str(work / f"voice_{i:02d}.{'wav' if offline else 'mp3'}")
            if offline:
                words, dur = _offline_voice(scene["text"], mp3)
            else:
                from .voice import synthesize
                words, dur = synthesize(scene["text"], cfg["voice"], cfg.get("voice_rate", "+0%"), mp3)
            for w in words:
                all_words.append({"word": w["word"], "start": w["start"] + offset, "end": w["end"] + offset})
            audio_parts.append(mp3)
            scene_lengths.append(dur)
            offset += dur
        total = offset
        print(f"Narration length: {total:.1f} s")

        # 3) footage: several quick shots per scene; the AI checks every clip fits and is family-friendly
        shots = []
        finder = None
        plan = []  # [(scene_index, seconds, terms, clip)]
        if not offline:
            from .footage import FootageFinder, download
            generic = (cat or {}).get("footage") or ["science laboratory", "abstract science", "microscope"]
            finder = FootageFinder(fallback_query=generic[0])
        per_shot = float(cfg.get("seconds_per_shot", 3.2))
        for i, (scene, length) in enumerate(zip(script["scenes"], scene_lengths)):
            count = max(1, math.ceil(length / per_shot))
            each = length / count
            for k in range(count):
                terms = scene.get("footage") or []
                terms = terms[k % len(terms):] + terms[:k % len(terms)] if terms else []
                clip = finder.find(terms, each) if finder else None
                plan.append([i, each, terms, clip])

        # AI-generated people (fictional) for the scenes the script marked with "person"
        if finder and int(cfg.get("ai_people_per_video", 3)) > 0:
            from .ai_people import generate as ai_person
            made, done_scenes = 0, set()
            for n, p in enumerate(plan):
                scene = script["scenes"][p[0]]
                if p[0] in done_scenes or not scene.get("person") or made >= int(cfg.get("ai_people_per_video", 3)):
                    continue
                done_scenes.add(p[0])
                img = ai_person(scene["person"], str(work / f"person_{n:03d}.jpg"))
                if img:
                    p[3] = {"ai_image": img, "thumb": img}
                    made += 1
            print(f"AI people: {made} image(s)")

        if finder and cfg.get("check_footage", True):
            from .script_writer import check_footage
            for round_ in range(2):  # check, swap the bad clips, check the swaps once more
                idx = [j for j, p in enumerate(plan) if p[3] and p[3].get("thumb") and not p[3].get("ok")]
                if not idx:
                    break
                verdict = check_footage(cfg, [{"thumb": plan[j][3]["thumb"],
                                               "text": script["scenes"][plan[j][0]]["text"]} for j in idx])
                bad = 0
                for j, v in zip(idx, verdict):
                    if v["safe"] and (v["fits"] or round_ == 1):
                        plan[j][3]["ok"] = True  # fits, or safe but loosely matching after one swap: keep it
                        continue
                    bad += 1
                    old = plan[j][3]
                    if round_ == 0:  # try the next most literal search term
                        plan[j][3] = finder.find(plan[j][2][1:] + plan[j][2][:1], plan[j][1])
                    if round_ == 1 or not plan[j][3]:
                        plan[j][3] = None
                    if not plan[j][3]:
                        # unsafe and no better match: use a generic science clip (still checked next round)
                        plan[j][3] = finder.find(generic, plan[j][1])
                        if plan[j][3] and round_ == 1:
                            plan[j][3]["ok"] = True
                    if plan[j][3] is old:
                        plan[j][3] = None
                print(f"Footage check round {round_ + 1}: {bad} of {len(idx)} clips replaced")

        for n, (i, each, terms, clip) in enumerate(plan):
            out = str(work / f"shot_{n:03d}.mp4")
            if clip and clip.get("ai_image"):
                from .ai_people import image_shot
                image_shot(clip["ai_image"], each, out)
                script["ai_people"] = True  # YouTube gets the "altered or synthetic content" label
            elif clip:
                raw = download(clip["link"], str(work / f"raw_{n:03d}.mp4"))
                make_shot(raw, each, out)
            elif offline:
                subprocess.run(
                    ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                     f"testsrc2=s=1280x720:d={each + 1:.2f}:r=30", "-c:v", "libx264",
                     str(work / f"raw_{n:03d}.mp4")], check=True)
                make_shot(str(work / f"raw_{n:03d}.mp4"), each, out)
            else:
                color_shot(each, out)
            shots.append(out)

        # 4) assemble
        silent = concat_shots(shots, str(work / "silent.mp4"))
        audio = concat_audio(audio_parts, str(work / "audio.wav"), _pick_music(cfg), float(cfg.get("music_volume", 0.1)))
        ass = build_ass(all_words, total, cfg, str(work / "captions.ass"), hook_text=script.get("hook_text", ""))
        vid_id = str(uuid.uuid4())
        OUT_DIR.mkdir(exist_ok=True)
        final = final_render(silent, audio, ass, str(OUT_DIR / f"{vid_id}.mp4"),
                             fonts_dir=str(ROOT / "fonts") if (ROOT / "fonts").exists() else None,
                             duration=total, bar_color=cfg.get("captions", {}).get("highlight_color", "00E5FF"))
        print(f"Rendered: {final}")

        if offline:
            return {"id": vid_id, "file": final, **script}

        # 5) upload; with auto_post on, it goes straight to "approved" and post.py publishes it
        from . import db
        dest = f"{datetime.now(timezone.utc):%Y-%m-%d}/{vid_id}.mp4"
        url = db.upload_file(final, dest)
        auto = bool(cfg.get("auto_post"))
        script["publish_at"] = publish_time(cat, cfg.get("slots_ahead", 2))
        row = db.insert_video({
            "id": vid_id,
            "topic": script["topic"],
            "title": script["title"][:95],
            "caption": script.get("caption", ""),
            "hashtags": script.get("hashtags", []),
            "script": script,
            "duration_s": round(total, 1),
            "video_path": dest,
            "video_url": url,
            "platforms": cfg.get("auto_platforms" if cfg.get("auto_post") else "platforms_default", []),
            "status": "posting" if auto else "pending",
            "results": {"review": {"ok": True, "note": f"AI review passed (hook {script['review'].get('hook_score')}/10)"}},
        })
        print(f"{'Posting' if auto else 'Queued for approval'}: {row['id']} - {row['title']}"
              + (f" (YouTube scheduled for {script['publish_at']})" if script.get("publish_at") else ""))
        if auto:  # post this video now (scheduled on YouTube for its morning slot)
            from .post import post_video
            post_video(row, cfg, local_file=final)
        Path(final).unlink(missing_ok=True)
        return row
    finally:
        shutil.rmtree(work, ignore_errors=True)


def report(cat: dict, error: str) -> None:
    """Tells the admin page how this series' latest try went."""
    from . import db
    try:
        db.set_setting(f"report_{cat['key']}", {"at": datetime.now(timezone.utc).isoformat(), "ok": not error,
                                                "error": error[:300]})
    except Exception as e:
        print(f"Could not save the report: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=None)
    ap.add_argument("--topic", type=str, default=None)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--category", type=str, default=None)
    args = ap.parse_args()
    cfg = load_config()
    if not args.offline:
        from . import db
        db.use_saved_keys()
        cfg = settings.load(cfg)
    cat = get_category(cfg, args.category)
    count = args.count or int(cfg.get("videos_per_run", 1))
    failures, error = 0, ""
    for i in range(count):
        topic = args.topic if i == 0 else None
        tries = 1 if topic else 3  # a topic the AI reviewer rejects is replaced by a new one
        for t in range(tries):
            try:
                if cat and cat.get("type") == "ai_video":
                    from .skit import VeoUnavailable, make_skit
                    try:
                        row = make_skit(cfg, cat)
                    except VeoUnavailable as e:  # no Veo access (billing off): make a normal video instead
                        print(f"Veo not available ({e}); using the '{cat.get('fallback')}' series instead")
                        orig = cat
                        fb = get_category(cfg, orig.get("fallback")) if orig.get("fallback") else None
                        # keep the original key/slot so a later morning try sees this slot as done
                        cat = dict(fb or {}, key=orig["key"], publish_et=orig.get("publish_et"))
                        row = make_video(cfg, topic=topic, offline=args.offline, cat=cat)
                else:
                    row = make_video(cfg, topic=topic, offline=args.offline, cat=cat)
            except Exception as e:
                row, error = None, str(e)
                print(f"Video {i + 1} attempt {t + 1} failed: {e}")
            if row and row.get("status") == "rejected":
                error = "The AI reviewer rejected every topic it tried (see the Rejected tab)."
            if row and row.get("status") != "rejected":
                break
        else:
            failures += 1
    if cat and not args.offline:
        report(cat, "" if failures < count else error)
    if failures == count:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
