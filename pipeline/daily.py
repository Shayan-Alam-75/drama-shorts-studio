#!/usr/bin/env python3
"""Daily pipeline: source a clip, render a Short, upload it, and update state."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.common import (  # noqa: E402
    FAILED_FILE, PROCESSED_FILE, QUOTA_FILE, STYLE_FILE, ROOT, STATE_DIR,
    log, quota_day, read_json, utc_now, write_json,
)
from pipeline.config import (  # noqa: E402
    BRAND_NAME, DRIVE_RENDERED_FOLDER_ID, DRIVE_STATE_FOLDER_ID, EST_COST_PER_UPLOAD,
    MAX_UPLOADS_PER_RUN_DEFAULT, MIN_UPLOAD_GAP_HOURS, QUOTA_DAILY_LIMIT, QUOTA_RESERVED, TAGLINE,
)
from pipeline.drive import build_drive, upload_file, upload_text  # noqa: E402
from pipeline.metadata import build_metadata  # noqa: E402
from pipeline.render_short import FFMPEG, make_preview_sheet, render_short  # noqa: E402
from pipeline.sources import discover_sources, fetch_source  # noqa: E402

OUT = ROOT / "out"
ART = OUT / "artifact"
MAX_ATTEMPTS = 3


def _load_processed():
    data = read_json(PROCESSED_FILE, {"version": 1, "items": {}})
    if not isinstance(data, dict) or "items" not in data:
        data = {"version": 1, "items": data if isinstance(data, dict) else {}}
    return data


def _load_quota():
    today = quota_day()
    q = read_json(QUOTA_FILE, {}) or {}
    if q.get("day") != today:
        q = {"day": today, "used_units": 0, "uploads": 0, "operations": []}
    q.setdefault("operations", [])
    return q


def _load_failed():
    data = read_json(FAILED_FILE, {"version": 1, "items": []})
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return data
    return {"version": 1, "items": []}


def _record_failed(failed, key, item, error, attempts):
    failed["items"].append({
        "at": utc_now(), "key": key, "name": item.get("name"), "drama": item.get("drama"),
        "error": str(error)[:500], "attempts": attempts,
    })
    failed["items"] = failed["items"][-200:]
    write_json(FAILED_FILE, failed)


def _available_uploads(q):
    remaining = QUOTA_DAILY_LIMIT - int(q.get("used_units") or 0) - QUOTA_RESERVED
    return max(0, remaining // EST_COST_PER_UPLOAD)


def _write_state(processed, quota):
    write_json(PROCESSED_FILE, processed)
    write_json(QUOTA_FILE, quota)


def _last_upload_at(processed):
    times = []
    for it in (processed.get("items") or {}).values():
        if isinstance(it, dict) and it.get("status") == "uploaded" and it.get("uploaded_at"):
            times.append(str(it["uploaded_at"]))
    return max(times) if times else None


def _mirror_state_drive(drive, processed, quota):
    if drive is None:
        return
    try:
        upload_text(drive, json.dumps(processed, indent=2, ensure_ascii=False) + "\n",
                    DRIVE_STATE_FOLDER_ID, "processed.json", "application/json")
        upload_text(drive, json.dumps(quota, indent=2, ensure_ascii=False) + "\n",
                    DRIVE_STATE_FOLDER_ID, "quota.json", "application/json")
    except Exception as e:  # noqa: BLE001
        log("[warn] drive state mirror failed:", str(e)[:250])


def _safe_name(text, limit=60):
    s = re.sub(r"[^\w\s-]", "", text or "").strip()
    s = re.sub(r"\s+", "_", s)
    return (s[:limit] or "short").strip("_")


def _write_artifact_meta(item, meta, render_info):
    ART.mkdir(parents=True, exist_ok=True)
    data = {
        "key": item.get("key"),
        "source_name": item.get("name"),
        "source_meta": {k: item.get(k) for k in
                        ("drama", "caption", "hook", "tags", "hashtags", "emoji", "start", "clip_duration", "credit") if k in item},
        "title": meta["title"],
        "description": meta["description"],
        "tags": meta["tags"],
        "render": render_info,
        "generated_at": utc_now(),
    }
    write_json(ART / "meta.json", data)
    return data


def _synthetic_source(dest):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=12",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=12",
        "-t", "12", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", str(dest),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError("synthetic source generation failed: " + p.stderr[-1000:])
    return dest


def _render_job(src, item, style, brand, tagline, stem="short"):
    OUT.mkdir(parents=True, exist_ok=True)
    ART.mkdir(parents=True, exist_ok=True)
    video = OUT / f"{stem}.mp4"
    thumb = OUT / "thumbnail.jpg"
    if item.get("source_type") == "mascot":
        from pipeline.mascot import render_mascot_short
        info = render_mascot_short(item, video, thumb, style, brand=brand, tagline=tagline)
    else:
        info = render_short(src, video, thumb, item, style, brand=brand, tagline=tagline)
    preview = make_preview_sheet(video, OUT / "preview_sheet.jpg", info["clip_duration"])
    shutil.copy2(thumb, ART / "thumbnail.jpg")
    shutil.copy2(preview, ART / "preview_sheet.jpg")
    return video, thumb, info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--synthetic-test", action="store_true")
    ap.add_argument("--max-uploads", type=int, default=MAX_UPLOADS_PER_RUN_DEFAULT)
    ap.add_argument("--privacy", default="public", choices=["public", "unlisted", "private"])
    ap.add_argument("--source-key", default="")
    args = ap.parse_args()

    BRAND = (os.environ.get("CHANNEL_NAME") or BRAND_NAME).strip() or "Drama Pulse"
    TAG = (os.environ.get("CHANNEL_TAGLINE") or TAGLINE).strip()
    style = read_json(STYLE_FILE, {}) or {}
    OUT.mkdir(parents=True, exist_ok=True)
    ART.mkdir(parents=True, exist_ok=True)
    is_dry = bool(args.dry_run or args.synthetic_test)

    log(f"[start] brand={BRAND!r} dry_run={is_dry} synthetic={args.synthetic_test} privacy={args.privacy}")

    if args.synthetic_test:
        src = _synthetic_source(OUT / "src" / "synthetic.mp4")
        item = {"key": "synthetic", "caption": "Pipeline Test Scene", "drama": "Synthetic Demo",
                "tags": ["test", "demo"], "emoji": "🤠🔥", "start": 0}
        meta = build_metadata(item, BRAND)
        video, thumb, info = _render_job(src, item, style, BRAND, TAG, stem="short")
        _write_artifact_meta(item, meta, info)
        write_json(ART / "render_check.json", {"validation": "ok", "render": info, "meta": meta})
        if is_dry:
            shutil.copy2(video, ART / "short.mp4")
        log("RENDER_CHECK " + json.dumps({"video": info["video"], "clip_duration": info["clip_duration"],
                                          "title": meta["title"]}, ensure_ascii=False))
        log("PIPELINE_DONE synthetic_test=ok")
        return

    processed = _load_processed()
    quota = _load_quota()
    failed = _load_failed()
    drive = None
    drive_error = ""
    try:
        drive = build_drive()
        log("[drive] service account ready")
    except Exception as e:  # noqa: BLE001
        drive_error = f"{type(e).__name__}: {e}"[:300]
        log("[warn] drive unavailable, continuing without Drive:", drive_error)

    candidates = discover_sources(drive)
    log(f"[sources] discovered {len(candidates)} candidate(s)")

    def state_of(key):
        return processed["items"].get(key) or {}

    ready = []
    for c in candidates:
        st = state_of(c["key"])
        if st.get("status") == "uploaded":
            continue
        if st.get("status") == "failed" and int(st.get("attempts") or 0) >= MAX_ATTEMPTS:
            continue
        ready.append(c)
    if args.source_key:
        ready = [c for c in ready if c["key"] == args.source_key]
        if not ready:
            log(f"[sources] source key not in ready list: {args.source_key}")
            write_json(ART / "summary.json", {"status": "source_not_found", "key": args.source_key,
                                              "known_ready": [c["key"] for c in candidates][:20]})
            write_json(STATE_DIR / "last_dry_run.json", {"at": utc_now(), "status": "source_not_found",
                                                         "key": args.source_key,
                                                         "known_ready": [c["key"] for c in candidates][:20]})
            log("PIPELINE_DONE source_not_found")
            return

    if is_dry:
        dry = {"at": utc_now(), "status": "no_sources", "tried": [], "failed": [], "drive_error": drive_error}
        if not ready:
            write_json(ART / "summary.json", {"status": "no_sources", "dry_run": True})
            write_json(STATE_DIR / "last_dry_run.json", dry)
            log("PIPELINE_DONE dry_run=no_sources")
            return
        for item in ready[:3]:
            key = item["key"]
            attempts = int(state_of(key).get("attempts") or 0) + 1
            src_path = None
            try:
                dry["tried"].append(key)
                log(f"[dry] source: {item.get('name')} key={key} drama={item.get('drama')!r}")
                if item.get("source_type") == "mascot":
                    src_path = None
                else:
                    src_path = fetch_source(drive, item, OUT / "src" / (_safe_name(item.get("name") or key) + ".mp4"))
                meta = build_metadata(item, BRAND)
                video, thumb, info = _render_job(src_path, item, style, BRAND, TAG, stem="short")
                _write_artifact_meta(item, meta, info)
                shutil.copy2(video, ART / "short.mp4")
                dry.update({"status": "ok", "key": key, "title": meta["title"],
                            "description": meta["description"], "tags": meta["tags"],
                            "render": info, "source": item.get("name")})
                write_json(ART / "render_check.json", {"validation": "ok", "render": info})
                log("RENDER_CHECK " + json.dumps({"video": info["video"], "title": meta["title"]}, ensure_ascii=False))
                log("PIPELINE_DONE dry_run=ok")
                break
            except Exception as e:  # noqa: BLE001
                log("[dry] ERROR", key, str(e)[:500])
                traceback.print_exc()
                err = f"{type(e).__name__}: {e}"
                dry["failed"].append({"key": key, "error": err[:500]})
                _record_failed(failed, key, item, err, attempts)
                dry["status"] = "failed"
            finally:
                if src_path is not None:
                    try:
                        src_path.unlink()
                    except OSError:
                        pass
        write_json(ART / "summary.json", dry)
        write_json(STATE_DIR / "last_dry_run.json", dry)
        log(f"PIPELINE_DONE dry_run={dry['status']}")
        return

    from pipeline.yt import QuotaExceeded, UploadFailed, build_client, get_channel, upload_video

    youtube = build_client()
    ch = get_channel(youtube)
    channel_id = ch["id"]
    channel_title = (ch.get("snippet") or {}).get("title", "")
    log(f"[youtube] channel: {channel_id} {channel_title!r}")

    available = _available_uploads(quota)
    max_uploads = min(args.max_uploads, MAX_UPLOADS_PER_RUN_DEFAULT, available)
    log(f"[quota] day={quota['day']} used={quota.get('used_units', 0)} available_uploads={available} max_this_run={max_uploads}")
    summary = {"status": "ok", "uploaded": [], "failed": [], "quota_before": dict(quota)}
    if max_uploads < 1:
        summary["status"] = "quota_exhausted"
        _write_state(processed, quota)
        _mirror_state_drive(drive, processed, quota)
        write_json(ART / "summary.json", summary)
        log("PIPELINE_DONE quota_exhausted")
        return

    gap_hours = float(MIN_UPLOAD_GAP_HOURS or 0)
    last_upload = _last_upload_at(processed)
    if gap_hours > 0 and last_upload:
        try:
            last_dt = datetime.fromisoformat(last_upload.replace("Z", "+00:00"))
            elapsed = (datetime.now(timezone.utc) - last_dt).total_seconds() / 3600.0
            if elapsed < gap_hours:
                summary["status"] = "spacing_wait"
                summary["last_upload_at"] = last_upload
                summary["hours_since_last"] = round(elapsed, 2)
                summary["min_gap_hours"] = gap_hours
                summary["next_upload_after_hours"] = round(gap_hours - elapsed, 2)
                processed["last_run"] = {"at": utc_now(), "uploads_done": 0, "privacy": args.privacy,
                                         "drive_error": drive_error, "status": "spacing_wait"}
                _write_state(processed, quota)
                _mirror_state_drive(drive, processed, quota)
                write_json(ART / "summary.json", summary)
                log(f"PIPELINE_DONE spacing_wait next_in={summary['next_upload_after_hours']}h")
                return
        except Exception as e:  # noqa: BLE001
            log("[warn] spacing check failed:", str(e)[:200])

    uploads_done = 0
    for item in ready:
        if uploads_done >= max_uploads:
            break
        if _available_uploads(quota) < 1:
            log("[quota] no more upload capacity today")
            break
        key = item["key"]
        st = state_of(key)
        attempts = int(st.get("attempts") or 0) + 1
        src_path = None
        try:
            log(f"[job] source: {item.get('name')} key={key} drama={item.get('drama')!r}")
            if item.get("source_type") == "mascot":
                src_path = None
            else:
                src_path = fetch_source(drive, item, OUT / "src" / (_safe_name(item.get("name") or key) + ".mp4"))
                if not src_path.exists() or src_path.stat().st_size < 100 * 1024:
                    raise RuntimeError("downloaded source is unexpectedly small")
            meta = build_metadata(item, BRAND)
            log(f"[job] title: {meta['title']}")
            video, thumb, info = _render_job(src_path, item, style, BRAND, TAG, stem="short")
            log(f"[job] rendered {info['video']['width']}x{info['video']['height']} {info['video']['fps']}fps "
                f"{info['video']['duration']}s {info['video']['size_bytes'] // 1024}KB audio={info.get('audio_mean_db')}dB")

            result = upload_video(
                youtube, video, thumb, meta["title"], meta["description"], meta["tags"],
                privacy=args.privacy, category_id="27" if item.get("source_type") == "mascot" else "24",
                language="ur",
                progress=lambda p: log(f"[upload] progress {p}%"),
            )
            vid = result["video_id"]
            uploads_done += 1
            quota["used_units"] = int(quota.get("used_units") or 0) + EST_COST_PER_UPLOAD
            quota["uploads"] = int(quota.get("uploads") or 0) + 1
            quota["operations"].append({
                "at": utc_now(), "op": "upload", "video_id": vid, "title": meta["title"],
                "estimated_units": EST_COST_PER_UPLOAD, "thumbnail_set": result.get("thumbnail_set"),
            })
            entry = {
                "status": "uploaded",
                "attempts": attempts,
                "key": key,
                "source_name": item.get("name"),
                "source_type": item.get("source_type"),
                "file_id": item.get("file_id"),
                "drama": meta["drama"],
                "caption": meta["caption"],
                "title": meta["title"],
                "video_id": vid,
                "url": result.get("url"),
                "watch_url": result.get("watch_url"),
                "privacy": result.get("privacy"),
                "thumbnail_set": result.get("thumbnail_set"),
                "thumbnail_error": result.get("thumbnail_error"),
                "uploaded_at": result.get("uploaded_at") or utc_now(),
                "render": info,
            }
            _write_artifact_meta(item, meta, info)
            if drive is not None:
                try:
                    date_prefix = time.strftime("%Y%m%d", time.gmtime())
                    stem = f"{date_prefix}_{_safe_name(meta['caption'], 40)}_{vid}"
                    up_video = upload_file(drive, video, DRIVE_RENDERED_FOLDER_ID, name=stem + ".mp4", mimetype="video/mp4")
                    up_thumb = upload_file(drive, thumb, DRIVE_RENDERED_FOLDER_ID, name=stem + ".jpg", mimetype="image/jpeg")
                    entry["drive_video"] = up_video.get("webViewLink")
                    entry["drive_thumb"] = up_thumb.get("webViewLink")
                    meta_json = json.dumps({**entry, "description": meta["description"], "tags": meta["tags"]},
                                           indent=2, ensure_ascii=False)
                    upload_text(drive, meta_json + "\n", DRIVE_RENDERED_FOLDER_ID, stem + ".json", "application/json")
                except Exception as e:  # noqa: BLE001
                    log("[warn] drive output archive failed:", str(e)[:250])
            processed["items"][key] = entry
            _write_state(processed, quota)
            _mirror_state_drive(drive, processed, quota)
            summary["uploaded"].append({"key": key, "video_id": vid, "url": entry["url"], "title": meta["title"]})
            log(f"[job] uploaded {entry['url']}")
        except QuotaExceeded as e:
            log("[quota] YouTube quota error; stopping:", str(e)[:250])
            summary["status"] = "quota_exceeded"
            break
        except UploadFailed as e:
            log("[upload] failed:", str(e)[:500])
            processed["items"][key] = {**st, "status": "failed", "attempts": attempts,
                                       "error": str(e)[:500], "failed_at": utc_now(), "name": item.get("name")}
            _write_state(processed, quota)
            _record_failed(failed, key, item, e, attempts)
            summary["failed"].append({"key": key, "error": str(e)[:300]})
        except Exception as e:  # noqa: BLE001
            log("[job] ERROR", key, str(e)[:500])
            traceback.print_exc()
            processed["items"][key] = {**st, "status": "failed", "attempts": attempts,
                                       "error": f"{type(e).__name__}: {e}"[:500],
                                       "failed_at": utc_now(), "name": item.get("name")}
            _write_state(processed, quota)
            _record_failed(failed, key, item, e, attempts)
            summary["failed"].append({"key": key, "error": str(e)[:300]})
        finally:
            if src_path is not None:
                try:
                    src_path.unlink()
                except OSError:
                    pass

    processed["last_run"] = {"at": utc_now(), "uploads_done": uploads_done, "privacy": args.privacy,
                             "drive_error": drive_error}
    _write_state(processed, quota)
    _mirror_state_drive(drive, processed, quota)
    summary["quota_after"] = quota
    summary["uploads_done"] = uploads_done
    write_json(ART / "summary.json", summary)
    log(f"PIPELINE_DONE uploads={uploads_done} failed={len(summary['failed'])} used_units={quota.get('used_units')}")


if __name__ == "__main__":
    main()
