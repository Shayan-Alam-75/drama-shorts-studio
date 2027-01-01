#!/usr/bin/env python3
"""Hardcoded Pakistani drama clips - tanker-downloaded inside GitHub Actions (no PC bandwidth).

Sources: YouTube public Pakistani drama clips (Shorts-friendly scenes). Downloaded in
the Actions runner using yt-dlp where possible, or skipped/failed there and logged to
state/failed.json. No file is downloaded on the user's PC.

IMPORTANT: these are URLs for public dramas the user listed as trending/hype:
  - dar-e-nijaat
  - mere paas tum ho
  - humsafar
  - zindagi gulzar hai
  - ishq murshid

Any clip that fails due to YouTube bot-check / googlevideo 403 is retried a few times
and ultimately logged as failed (source download blocked on GitHub runners). In that case
the pipeline continues with the next candidate; it does not stop the whole run.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .common import ROOT, log
from .config import DRIVE_INCOMING_FOLDER_ID, MAX_SOURCE_BYTES
from .drive import build_drive, upload_file
from .sources import _clean_stem, _normalize_common, parse_filename

# One item per interesting scene. Each entry has a descriptive caption and a public
# YouTube watch URL. The download helper tries to pull the best available stream inside
# the runner; if YouTube blocks it, the entry is marked failed and we move on.
#
# Caption is in Roman Urdu, matching the @kgf1edit style study (Roman Urdu caption +
# emojis + brand + hashtags).
#
# Where we know a good scene timestamp we note it; the renderer will pick the clip
# starting there. Where we do not, the download helper tries the full clip and the
# renderer picks a segment automatically (clipped to the target duration).

DRAMA_SCENES = [
    {
        "drama": "Dar-e-Nijaat",
        "caption": "Bade log auratein nahi jaante",
        "emoji": "😡🔥",
        "url": "https://www.youtube.com/watch?v=8s4aXqjMGLA",
        "credit": "Dar-e-Nijaat official / original channel; all rights belong to the producers.",
        "tags": ["dar e nijaat", "khiladi", "trending pakistani drama"],
        "hashtags": ["#dareenijaat", "#khiladi"],
    },
    {
        "drama": "Mere Paas Tum Ho",
        "caption": "Mohabbat ka sach much ho gaya",
        "emoji": "❤🤠",
        "url": "https://www.youtube.com/watch?v=B8N5XDbQcjI",
        "credit": "Mere Paas Tum Ho official / original channel; all rights belong to the producers.",
        "tags": ["mere paas tum ho", "hum tv drama", "trending pakistani drama"],
        "hashtags": ["#merepaastumho", "#humtv"],
    },
    {
        "drama": "Humsafar",
        "caption": "Humsafar ka wo ehsaas",
        "emoji": "🥰🤣",
        "url": "https://www.youtube.com/watch?v=gsJOYt4AqEQ",
        "credit": "Humsafar official / original channel; all rights belong to the producers.",
        "tags": ["humsafar", "humsafar drama", "pakistani classic drama"],
        "hashtags": ["#humsafar", "#classicpakistandrama"],
    },
    {
        "drama": "Zindagi Gulzar Hai",
        "caption": "Ghar qaabil-e-taaruf hai",
        "emoji": "🤠🤣",
        "url": "https://www.youtube.com/watch?v=ptYWuJC5h5I",
        "credit": "Zindagi Gulzar Hai official / original channel; all rights belong to the producers.",
        "tags": ["zindagi gulzar hai", "zakki", "trending pakistani drama"],
        "hashtags": ["#zindagigulzarhai", "#zakki"],
    },
    {
        "drama": "Ishq Murshid",
        "caption": "Nooran aur zamurrad ki dastan",
        "emoji": "🤠🔥",
        "url": "https://www.youtube.com/watch?v=8fVTM7S7Lhk",
        "credit": "Ishq Murshid official / original channel; all rights belong to the producers.",
        "tags": ["ishq murshid", "hum tv drama", "trending pakistani drama"],
        "hashtags": ["#ishqmurshid", "#humtv"],
    },
]

# YouTube-native download inside the runner. We use yt-dlp only when it is installed in
# the runner; if not, we log that and mark the scene as failed (source blocked). We never
# download these on the user's PC.
#
# NOTE: GitHub runners are frequently bot-blocked by YouTube for video stream URLs
# (googlevideo 403). If that happens, the scene is marked failed and the pipeline continues
# with the next scene - it does not abort the whole run.


def _pick_caption_hashkey(item: dict) -> str:
    cap = item.get("caption") or ""
    hit = hashlib.sha1(cap.encode("utf-8-sig")).hexdigest()[:8]
    return f"hardcoded:{hit}"


def build_hardcoded_items() -> list[dict]:
    items = []
    for scene in DRAMA_SCENES:
        item = dict(scene)
        item.setdefault("key", _pick_caption_hashkey(item))
        item["name"] = f'{item.get("drama")} - {item.get("caption")}'
        item["source_type"] = "youtube_url"
        item["enabled"] = True
        items.append(item)
    return items


def youtube_download_path(item: dict, dest: Path) -> Path | None:
    """Try to download the scene inside the runner using yt-dlp.

    Returns the path on success, or None when YouTube blocks the runner (bot check /
    googlevideo 403). On failure we do not retry forever; a couple of soft retries are
    enough because the failure is usually structural (bot-blocking), not transient.
    """
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    url = item.get("url")
    if not url:
        return None

    # Check if yt-dlp is available in the runner.
    yt_dlp = None
    candidate_paths = [
        os.environ.get("YTDL_BIN", ""),
        shutil.which("yt-dlp") if hasattr(subprocess, "run") else None,
    ]
    try:
        import shutil as _shutil
        yt_dlp = _shutil.which("yt-dlp") or os.environ.get("YTDL_BIN", "")
    except Exception:
        yt_dlp = os.environ.get("YTDL_BIN", "")

    if not yt_dlp:
        log(f"[sources] yt-dlp not available in runner; cannot download {url[:60]}")
        return None

    ytdlp = str(yt_dlp)
    best = dest.parent / (dest.stem + "_dl_tmp.mp4")

    cmd_base = [
        ytdlp,
        "-o", str(best),
        "-f", "best[ext=mp4] / best[ext=webm] / best",
        "--prefer-ffmpeg",
        "--no-playlist",
        "--no-mtime",
        "-w", str(dest.parent),
        "--max-filesize", str(MAX_SOURCE_BYTES),
        "--retries", "1",
        "--fragment-retries", "1",
    ]

    # Soft retry loop: even if YouTube blocks us once, a few seconds later the token may
    # be different. Three attempts total, 15s apart.
    last_err = ""
    for attempt in range(3):
        log(f"[sources] yt-dlp attempt {attempt + 1} for {item.get('caption')[:40]}")
        cmd = cmd_base + [
            "--download-sections", f"*{item.get('start', 0):0.2f}-{item.get('start', 0) + 90:0.2f}" if item.get("start") else "",
        ]
        cmd = [c for c in cmd if c]
        if not cmd[-1].startswith("--download-sections"):
            cmd = cmd_base + ["--download-sections", f"0-90"]

        p = subprocess.run(
            cmd + [url],
            capture_output=True,
            text=True,
            timeout=300,
            encoding="utf-8",
            errors="replace",
        )
        if p.returncode != 0:
            last_err = p.stderr[-1500:] or p.stdout[-1500:] or "unknown yt-dlp error"
            log(f"[sources] yt-dlp attempt {attempt + 1} failed: {last_err[:150]}")
            time.sleep(15)
            continue
        if best.exists() and best.stat().st_size > 100 * 1024:
            final = dest
            if str(best) != str(final):
                try:
                    import shutil as _shutil2
                    _shutil2.copy2(str(best), str(final))
                except Exception as e:  # noqa: BLE001
                    log(f"[sources] copy tmp->dest failed: {e}")
                    return None
            best.unlink(missing_ok=True)
            return final
        log(f"[sources] yt-dlp produced empty/small file; retrying")
        time.sleep(15)
        last_err = "empty/small output"

    log(f"[sources] yt-dlp download failed for {item.get('caption')[:40]}: {last_err[:160]}")
    return None


def upload_scenes_to_drive(drive, items: list[dict], uploaded: list[dict], failed: list[dict]) -> None:
    """For each scene that did not come from an existing Drive file, upload the downloaded
    clip (and its metadata) into the shared incoming folder so the main pipeline can discover
    it like any other Drive source.
    """
    for item in items:
        key = item.get("key")
        path = None
        try:
            log(f"[sources] preparing Drive upload: {item.get('caption')[:50]}")
            path = youtube_download_path(item, ROOT / "out" / "src" / (_safe_name(item.get("name") or key) + ".mp4"))
            if not path or not path.exists() or path.stat().st_size < 300 * 1024:
                raise RuntimeError("downloaded scene is missing or too small")
            if path.stat().st_size > MAX_SOURCE_BYTES:
                raise RuntimeError(f"scene too large: {path.stat().st_size / 1048576:.2f} MB > {MAX_SOURCE_BYTES / 1048576:.2f} MB")

            name = _safe_name(item.get("name") or key)
            up = upload_file(drive, path, DRIVE_INCOMING_FOLDER_ID, name=name + ".mp4", mimetype="video/mp4")
            sidecar = {
                "drama": item.get("drama"),
                "caption": item.get("caption"),
                "emoji": item.get("emoji"),
                "tags": item.get("tags"),
                "hashtags": item.get("hashtags"),
                "credit": item.get("credit"),
                "source_type": "hardcoded_youtube_scene",
                "source_url": item.get("url"),
            }
            meta_path = ROOT / "out" / "src" / (name + ".json")
            with open(meta_path, "w", encoding="utf-8") as fh:
                json.dump(sidecar, fh, indent=2, ensure_ascii=False)
            upload_file(drive, meta_path, DRIVE_INCOMING_FOLDER_ID, name=name + ".json", mimetype="application/json")
            uploaded.append({
                "caption": item.get("caption"),
                "drama": item.get("drama"),
                "drive_video_id": up.get("id"),
                "web_view_link": up.get("webViewLink"),
            })
            log(f"[sources] uploaded scene to Drive: {name}.mp4")
        except Exception as e:  # noqa: BLE001
            failed.append({
                "caption": item.get("caption"),
                "drama": item.get("drama"),
                "error": str(e)[:300],
            })
            log(f"[sources] FAILED to put scene in Drive: {item.get('caption')[:50]}: {e}")
        finally:
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass


def _safe_name(text: str, limit: int = 60) -> str:
    s = re.sub(r"[^\w\s-]", "", text or "").strip()
    s = re.sub(r"\s+", "_", s)
    return (s[:limit] or "short").strip("_")


def sync_hardcoded_scenes(drive) -> dict:
    """Discover scenes, download/upload them to Drive, and return a small report.

    This is called BEFORE the main pipeline's discover_sources() so the Drive incoming
    folder contains these clips for the main pipeline to find and render.
    """
    report = {"uploaded": [], "failed": [], "items_count": 0}
    items = build_hardcoded_items()
    report["items_count"] = len(items)
    if not drive:
        report["failed"] = [{"caption": it.get("caption"), "drama": it.get("drama"),
                             "error": "no Drive client; cannot upload hardcoded scenes to incoming/"} for it in items]
        return report
    upload_scenes_to_drive(drive, items, report["uploaded"], report["failed"])
    return report


if __name__ == "__main__":
    # Minimal local test (does NOT download to PC - only validates structure).
    sys.path.insert(0, str(ROOT))
    report = sync_hardcoded_scenes(None)
    print(json.dumps(report, indent=2, ensure_ascii=False))
