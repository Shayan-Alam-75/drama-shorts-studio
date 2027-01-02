"""Discover source clips in Google Drive and pipeline/sources.json."""
from __future__ import annotations

import re
from pathlib import Path

from .common import SOURCES_FILE, log, read_json
from .config import DRIVE_INCOMING_FOLDER_ID, MAX_SOURCE_BYTES
from .drive import download_file, download_json, list_folder
from .metadata import DEFAULT_EMOJIS

VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi")


def load_manifest():
    data = read_json(SOURCES_FILE, {"items": []}) or {}
    items = data.get("items") or []
    out = []
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        if it.get("enabled", True) is False:
            continue
        it = dict(it)
        it["key"] = str(it.get("key") or it.get("id") or f"manifest:{i}")
        if "drive_file_id" in it:
            it.setdefault("source_type", "drive_file")
        elif "url" in it:
            it.setdefault("source_type", "url")
        out.append(it)
    return out


def _clean_stem(name):
    stem = re.sub(r"\.[^.]+$", "", name or "")
    stem = stem.replace("_", " ").strip()
    return re.sub(r"\s+", " ", stem)


def parse_filename(name):
    """Fallback for clips dropped in Drive without a JSON sidecar.

    Naming convention: 'Drama Name - Caption text #tag1 #tag2.mp4'
    """
    stem = _clean_stem(name)
    hashtags = re.findall(r"#\w+", stem)
    caption = re.sub(r"#\w+", "", stem).strip()
    drama = "Pakistani Drama"
    if " - " in caption:
        drama, caption = caption.split(" - ", 1)
    lines = [s.strip() for s in re.split(r"\s*\|\s*", caption) if s.strip()]
    title = lines[0] if lines else caption
    return {
        "drama": drama.strip() or "Pakistani Drama",
        "caption": title.strip() or _clean_stem(name),
        "hashtags": hashtags,
    }


def _normalize_common(it, name):
    if not it.get("caption"):
        parsed = parse_filename(name or it.get("name") or "")
        it["caption"] = it.get("caption") or parsed["caption"]
        it["drama"] = it.get("drama") or parsed["drama"]
        it.setdefault("hashtags", parsed["hashtags"])
    if not it.get("emoji"):
        cap = it.get("caption") or ""
        it["emoji"] = DEFAULT_EMOJIS[sum(ord(c) for c in cap) % len(DEFAULT_EMOJIS)]
    return it


def discover_sources(drive, manifest=None):
    """Return unprocessed candidate source items: Drive incoming folder first, then manifest."""
    manifest = manifest if manifest is not None else load_manifest()
    candidates = []

    files = []
    if drive is not None:
        try:
            files = list_folder(drive, DRIVE_INCOMING_FOLDER_ID)
        except Exception as e:  # noqa: BLE001
            log("[sources] drive listing failed, continuing with manifest:", str(e)[:250])

    sidecars = {}
    for f in files:
        name = f.get("name") or ""
        if name.lower().endswith(".json"):
            sidecars[re.sub(r"\.json$", "", name, flags=re.I)] = f

    for f in sorted(files, key=lambda x: x.get("createdTime") or ""):
        name = f.get("name") or ""
        mime = f.get("mimeType") or ""
        if not (mime.startswith("video/") or name.lower().endswith(VIDEO_EXTS)):
            continue
        size = int(f.get("size") or 0)
        if size > MAX_SOURCE_BYTES:
            log(f"[sources] skip {name}: {size / 1048576:.0f} MB > limit {MAX_SOURCE_BYTES / 1048576:.0f} MB")
            continue
        stem = re.sub(r"\.[^.]+$", "", name)
        meta = {}
        sc = sidecars.get(stem)
        if sc:
            try:
                meta = download_json(drive, sc["id"])
                if not isinstance(meta, dict):
                    meta = {}
            except Exception as e:  # noqa: BLE001
                log(f"[sources] sidecar {sc.get('name')} failed: {str(e)[:150]}")
        item = {
            **meta,
            "key": f"drive:{f['id']}",
            "source_type": "drive_file",
            "file_id": f["id"],
            "name": name,
            "size": size,
            "created_time": f.get("createdTime"),
            "web_link": f.get("webViewLink"),
            "sidecar": bool(meta),
        }
        _normalize_common(item, name)
        candidates.append(item)

    for it in manifest:
        it = dict(it)
        it["name"] = it.get("name") or it.get("caption") or it.get("key")
        if it.get("source_type") == "drive_file" and not it.get("file_id") and it.get("drive_file_id"):
            it["file_id"] = it["drive_file_id"]
        _normalize_common(it, it.get("name"))
        candidates.append(it)

    seen, out = set(), []
    for it in candidates:
        if it["key"] in seen:
            continue
        seen.add(it["key"])
        out.append(it)
    return out


def fetch_source(drive, item, dest):
    """Download a candidate clip to dest. Returns Path."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    kind = item.get("source_type")
    if kind == "drive_file":
        log(f"[source] downloading Drive file {item.get('name')} ({item['file_id']})")
        return download_file(drive, item["file_id"], dest)
    if kind == "url":
        url = item["url"]
        if "youtube.com" in url or "youtu.be" in url:
            raise RuntimeError(
                "YouTube video streams are blocked from GitHub runners (bot check). "
                "Put the source clip in the Drive incoming folder instead."
            )
        import requests

        log(f"[source] downloading URL {url[:90]}")
        with requests.get(url, stream=True, timeout=120, headers={"User-Agent": "Mozilla/5.0"}) as r:
            r.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in r.iter_content(1024 * 512):
                    if chunk:
                        fh.write(chunk)
        log(f"[source] downloaded {dest.stat().st_size / 1048576:.1f} MB")
        return dest
    raise RuntimeError(f"Unsupported source_type: {kind}")
