#!/usr/bin/env python3
"""Study a YouTube Shorts channel from inside GitHub Actions.

Downloads each Short at low resolution, extracts a frame every 0.5 s, builds
contact sheets, measures visual/audio editing features, and writes a report.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CHANNEL_HANDLE = "kgf1edit"
CHANNEL_SHORTS_URL = f"https://www.youtube.com/@{CHANNEL_HANDLE}/shorts"
CHANNEL_ABOUT_URL = f"https://www.youtube.com/@{CHANNEL_HANDLE}/about"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
FONT_PATH = None
for cand in (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
):
    if os.path.isfile(cand):
        FONT_PATH = cand
        break


def log(*a):
    print(*a, flush=True)


def run(cmd, timeout=600, check=False):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                       encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(cmd[:6])}\n{p.stderr[-1500:]}")
    return p


def yt_dlp(*args, timeout=300):
    return run([sys.executable, "-m", "yt_dlp", "--no-warnings", "--socket-timeout", "20", "--retries", "2", *args], timeout=timeout)


def http_get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    return urllib.request.urlopen(req, timeout=timeout).read()


def parse_views(text):
    text = text or ""
    m = re.search(r"([\d.,]+)\s*(thousand|million|billion|[KMB])?\s*views?", text, re.I)
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    mult = {"": 1, "k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}[unit]
    return int(round(n * mult))


def fetch_channel_listing():
    html = http_get(CHANNEL_SHORTS_URL).decode("utf-8", "replace")
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S)
    if not m:
        return []
    data = json.loads(m.group(1))
    items = []

    def walk(o):
        if isinstance(o, dict):
            if "shortsLockupViewModel" in o:
                s = o["shortsLockupViewModel"]
                vid = None
                m2 = re.search(r"/shorts/([\w-]{11})", json.dumps(s))
                if m2:
                    vid = m2.group(1)
                if not vid:
                    m2 = re.search(r"shorts-shelf-item-([\w-]{11})", s.get("entityId", ""))
                    vid = m2.group(1) if m2 else None
                acc = s.get("accessibilityText", "")
                title = acc.split(",")[0].strip()
                thumb = None
                s2 = json.dumps(s)
                m3 = re.search(r'"url":"(https://i\.ytimg\.com/vi/[\w-]{11}/[^"]+)"', s2)
                if m3:
                    thumb = m3.group(1).replace("\\u0026", "&")
                items.append({"id": vid, "title": title, "accessibility": acc,
                              "views_display": parse_views(acc), "listing_thumb": thumb})
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(data)
    # de-duplicate, preserve order
    out, seen = [], set()
    for it in items:
        if it["id"] and it["id"] not in seen:
            seen.add(it["id"])
            out.append(it)
    return out


def fetch_about():
    info = {}
    try:
        html = http_get(CHANNEL_ABOUT_URL).decode("utf-8", "replace")
        m = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S)
        if m:
            d = json.loads(m.group(1))
            stack = [d]
            while stack:
                o = stack.pop()
                if isinstance(o, dict):
                    if "aboutChannelViewModel" in o:
                        a = o["aboutChannelViewModel"]
                        info = {
                            "subscriberCountText": a.get("subscriberCountText"),
                            "viewCountText": a.get("viewCountText"),
                            "videoCountText": a.get("videoCountText"),
                            "joinedDateText": (a.get("joinedDateText") or {}).get("content"),
                            "canonicalChannelUrl": a.get("canonicalChannelUrl"),
                            "channelId": a.get("channelId"),
                            "description": a.get("description"),
                        }
                        break
                    stack.extend(o.values())
                elif isinstance(o, list):
                    stack.extend(o)
        urls = re.findall(r"https://yt3\.googleusercontent\.com/[^\"\\]+", html)
        avatar = next((u for u in urls if "=s900" in u or "=s800" in u), None)
        if not avatar:
            avatar = next((u for u in urls if "=s" in u and "fcrop" not in u), None)
        banner = next((u for u in urls if "fcrop64=1,00005a57ffffa5a8" in u and "w2560" in u), None)
        if not banner:
            banner = next((u for u in urls if "fcrop64=1,00005a57ffffa5a8" in u), None)
        info["avatar_url"] = avatar
        info["banner_url"] = banner
    except Exception as e:  # noqa: BLE001
        info["error"] = str(e)
    return info


PLAYER_CACHE = {}


def fetch_player(vid, retries=3):
    """Fetch the public Shorts page and parse ytInitialPlayerResponse directly."""
    if vid in PLAYER_CACHE:
        return PLAYER_CACHE[vid]
    urls = [f"https://www.youtube.com/shorts/{vid}", f"https://www.youtube.com/watch?v={vid}"]
    last = "unknown error"
    for attempt in range(retries):
        for url in urls:
            try:
                html = http_get(url, timeout=45).decode("utf-8", "replace")
                m = re.search(r"var ytInitialPlayerResponse = (\{.*?\});(?:var|</script>)", html, re.S)
                if not m:
                    last = "no ytInitialPlayerResponse in page"
                    continue
                pr = json.loads(m.group(1))
                status = (pr.get("playabilityStatus") or {}).get("status")
                if status == "OK" or pr.get("streamingData"):
                    PLAYER_CACHE[vid] = (pr, None)
                    return pr, None
                last = f"playability={status} {(pr.get('playabilityStatus') or {}).get('reason')}"
            except Exception as e:  # noqa: BLE001
                last = f"{type(e).__name__}: {e}"
            time.sleep(1.5)
        time.sleep(2 + attempt * 2)
    PLAYER_CACHE[vid] = (None, last)
    return None, last


def meta_from_player(pr, listing):
    vd = pr.get("videoDetails") or {}
    mf = (pr.get("microformat") or {}).get("playerMicroformatRenderer") or {}
    publish = mf.get("publishDate") or mf.get("uploadDate") or ""
    upload_date = publish[:10].replace("-", "")
    try:
        vc = int(vd["viewCount"]) if vd.get("viewCount") is not None else None
    except Exception:  # noqa: BLE001
        vc = None
    try:
        dur = float(vd.get("lengthSeconds") or 0) or None
    except Exception:  # noqa: BLE001
        dur = None
    return {
        "id": vd.get("videoId") or listing.get("id"),
        "title": vd.get("title") or listing.get("title") or "",
        "description": vd.get("shortDescription") or "",
        "tags": vd.get("keywords") or [],
        "view_count": vc if vc is not None else listing.get("views_display"),
        "duration": dur,
        "upload_date": upload_date,
        "categories": [mf.get("category")] if mf.get("category") else [],
        "webpage_url": f"https://www.youtube.com/shorts/{listing.get('id')}",
        "metadata_source": "page_player_response",
    }


def get_video_metadata(vid, listing, retries=2):
    pr, err = fetch_player(vid, retries=retries)
    if pr:
        meta = meta_from_player(pr, listing)
    else:
        meta = {
            "id": vid,
            "title": listing.get("title") or "",
            "view_count": listing.get("views_display"),
            "description": "",
            "tags": [],
            "duration": None,
            "upload_date": None,
            "metadata_error": err,
        }
    meta["id"] = vid
    if meta.get("view_count") is None:
        meta["view_count"] = listing.get("views_display")
    meta["upload_date"] = meta.get("upload_date") or ""
    meta["listing"] = listing
    return meta


def download_video(vid, dest, retries=2):
    """Download the progressive 360p muxed stream (itag 18) from the page player response."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 200_000:
        return True, "cached"
    last = ""
    for attempt in range(retries):
        pr, err = fetch_player(vid, retries=2)
        if not pr:
            last = f"page fetch failed: {err}"
            time.sleep(3 + attempt * 3)
            continue
        fmts = (pr.get("streamingData") or {}).get("formats") or []
        cands = sorted(
            [f for f in fmts if f.get("url")],
            key=lambda f: (0 if f.get("itag") == 18 else 1, abs((f.get("height") or 0) - 360)),
        )
        if not cands:
            return False, "no progressive format URL (adaptive streams are SABR-only)"
        f = cands[0]
        try:
            req = urllib.request.Request(f["url"], headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=90) as r, open(dest, "wb") as fo:
                while True:
                    chunk = r.read(1024 * 256)
                    if not chunk:
                        break
                    fo.write(chunk)
            size = dest.stat().st_size if dest.exists() else 0
            if size > 200_000:
                return True, f"ok itag={f.get('itag')} {f.get('width')}x{f.get('height')} {size // 1024}KB"
            last = f"downloaded too small ({size} bytes)"
        except Exception as e:  # noqa: BLE001
            last = f"download error: {type(e).__name__}: {e}"
        time.sleep(3 + attempt * 4)
    return False, last


def ffprobe_json(path):
    p = run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=60)
    try:
        return json.loads(p.stdout)
    except Exception:  # noqa: BLE001
        return {}


def extract_frames(video, outdir, fps=2, width=180, height=320):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    # keep aspect but target 9:16
    p = run([FFMPEG, "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={width}:{height}:flags=lanczos",
             "-q:v", "3", str(outdir / "f_%05d.jpg")], timeout=600)
    return sorted(outdir.glob("f_*.jpg")), p.stderr


def sheet_pages(frames, outdir, prefix, cols=8, rows=5, tw=108, th=192, start=0.0, step=0.5, page_offset=0):
    """Build contact sheets, 0.5 s frames by default."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    per = cols * rows
    paths = []
    font = ImageFont.truetype(FONT_PATH, 11) if FONT_PATH else ImageFont.load_default()
    for pi in range(0, len(frames), per):
        chunk = frames[pi:pi + per]
        sheet = Image.new("RGB", (cols * tw, rows * th), (12, 12, 12))
        d = ImageDraw.Draw(sheet)
        for j, fp in enumerate(chunk):
            try:
                im = Image.open(fp).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
            except Exception:  # noqa: BLE001
                continue
            x = (j % cols) * tw
            y = (j // cols) * th
            sheet.paste(im, (x, y))
            t = start + (page_offset + pi + j) * step
            label = f"{int(t // 60):02d}:{t % 60:04.1f}"
            d.rectangle([x, y, x + 52, y + 14], fill=(0, 0, 0))
            d.text((x + 3, y + 1), label, font=font, fill=(255, 235, 80))
        out = outdir / f"{prefix}_p{page_offset // per + pi // per + 1:02d}.jpg"
        sheet.save(out, quality=76, optimize=True)
        paths.append(out.name)
    return paths


def build_overview(frames, out_path, step_secs=1.0):
    use = frames[::max(1, int(round(step_secs * 2)))]
    cols = 10
    tw, th = 126, 224
    rows = max(1, math.ceil(len(use) / cols))
    sheet = Image.new("RGB", (cols * tw, rows * th), (12, 12, 12))
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(FONT_PATH, 12) if FONT_PATH else ImageFont.load_default()
    for i, fp in enumerate(use):
        try:
            im = Image.open(fp).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        except Exception:  # noqa: BLE001
            continue
        x, y = (i % cols) * tw, (i // cols) * th
        sheet.paste(im, (x, y))
        d.rectangle([x, y, x + 48, y + 15], fill=(0, 0, 0))
        d.text((x + 3, y + 1), f"{i * step_secs:.0f}s", font=font, fill=(255, 235, 80))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=78, optimize=True)
    return Path(out_path).name


def detect_cuts_scenedetect(video):
    try:
        from scenedetect import open_video, SceneManager
        from scenedetect.detectors import ContentDetector
        v = open_video(str(video))
        sm = SceneManager()
        sm.add_detector(ContentDetector(threshold=27.0, min_scene_len=8))
        sm.detect_scenes(v, show_progress=False)
        scenes = sm.get_scene_list(start_in_scene=True)
        fps = float(v.frame_rate) if getattr(v, "frame_rate", None) else 25.0
        out = []
        for st, en in scenes:
            out.append({"start": round(st.get_seconds(), 3), "end": round(en.get_seconds(), 3)})
        return out, "scenedetect"
    except Exception as e:  # noqa: BLE001
        return None, f"scenedetect unavailable: {e}"


def audio_profile(video):
    res = {}
    # PCM mono 16k
    p = subprocess.run([FFMPEG, "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                       capture_output=True, timeout=300)
    raw = np.frombuffer(p.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    if len(raw) < 1600:
        return {"error": "no audio"}
    sr = 16000
    # RMS per 0.1 s
    hop = sr // 10
    n = len(raw) // hop
    chunks = raw[:n * hop].reshape(n, hop)
    rms = np.sqrt(np.mean(chunks ** 2, axis=1) + 1e-12)
    res["audio_rms_mean"] = float(np.mean(rms))
    res["audio_rms_median"] = float(np.median(rms))
    res["audio_rms_p95"] = float(np.percentile(rms, 95))
    res["opening3_rms"] = float(np.mean(rms[:30])) if len(rms) >= 5 else float(np.mean(rms))
    res["silence_ratio"] = float(np.mean(rms < 0.003))
    # spectral flux / onset envelope
    win = 640  # 40 ms
    hop2 = 160  # 10 ms
    if len(raw) >= win:
        nfr = 1 + (len(raw) - win) // hop2
        idx = np.arange(win)[None, :] + hop2 * np.arange(nfr)[:, None]
        frames = raw[idx] * np.hanning(win)[None, :]
        mag = np.abs(np.fft.rfft(frames, axis=1))
        flux = np.maximum(0, np.diff(mag, axis=0)).sum(axis=1)
        flux = flux / (np.mean(flux) + 1e-9)
        res["onset_strength_mean"] = float(np.mean(flux))
        # beat periodicity via autocorrelation of onset envelope
        f = flux - np.mean(flux)
        denom = float(np.sum(f * f)) + 1e-9
        ac = np.correlate(f, f, mode="full")[len(f) - 1:] / denom
        lo, hi = int(0.30 / 0.01), int(1.0 / 0.01)  # 30..100 frames = 0.3..1.0 s
        seg = ac[lo:min(hi, len(ac))]
        if len(seg) > 3:
            k = int(np.argmax(seg)) + lo
            res["beat_strength"] = float(ac[k])
            res["tempo_bpm"] = float(60.0 / (k * 0.01))
        else:
            res["beat_strength"] = 0.0
            res["tempo_bpm"] = 0.0
        # spectral flatness
        mag2 = mag + 1e-9
        gm = np.exp(np.mean(np.log(mag2), axis=1))
        am = np.mean(mag2, axis=1)
        res["spectral_flatness_median"] = float(np.median(gm / am))
        res["spectral_centroid_hz_median"] = float(np.median(
            np.sum(mag * (np.fft.rfftfreq(win, 1 / sr))[None, :], axis=1) / (np.sum(mag, axis=1) + 1e-9)))
    # loudness
    try:
        ln = run([FFMPEG, "-hide_banner", "-nostats", "-i", str(video), "-vn", "-af", "loudnorm=print_format=json", "-f", "null", "-"], timeout=180)
        m = re.search(r"\{\s*\"input_i\".*?\}", ln.stderr, re.S)
        if m:
            j = json.loads(m.group(0))
            res["lufs_integrated"] = float(j.get("input_i", 0))
            res["lufs_true_peak"] = float(j.get("input_tp", 0))
            res["lufs_lra"] = float(j.get("input_lra", 0))
    except Exception:  # noqa: BLE001
        pass
    return res


def ocr_profile(video, work, duration, langs="eng+urd"):
    try:
        import pytesseract
        from pytesseract import Output
    except Exception:  # noqa: BLE001
        return {"error": "pytesseract unavailable"}
    odir = Path(work) / "ocr"
    odir.mkdir(parents=True, exist_ok=True)
    for f in odir.glob("*.jpg"):
        f.unlink()
    fps = 1 / 2.0
    run([FFMPEG, "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale=360:640:flags=lanczos", "-q:v", "3",
         str(odir / "o_%04d.jpg")], timeout=300)
    frames = sorted(odir.glob("o_*.jpg"))
    texts = []
    kgf_frames = 0
    word_counts = {}
    for i, fp in enumerate(frames):
        try:
            img = Image.open(fp).convert("RGB")
            data = pytesseract.image_to_data(img, lang=langs, output_type=Output.DICT, config="--psm 6")
        except Exception:  # noqa: BLE001
            try:
                data = pytesseract.image_to_data(img, lang="eng", output_type=Output.DICT, config="--psm 6")
            except Exception:  # noqa: BLE001
                continue
        words = []
        for txt, conf in zip(data.get("text", []), data.get("conf", [])):
            txt = (txt or "").strip()
            try:
                c = float(conf)
            except Exception:  # noqa: BLE001
                c = -1
            if len(txt) >= 2 and c >= 55:
                words.append(txt)
                word_counts[txt] = word_counts.get(txt, 0) + 1
        txt = " ".join(words).strip()
        if txt:
            texts.append({"t": i * 2, "text": txt[:200]})
        low = txt.lower()
        if "kgf" in low or "edits" in low or "kgf1" in low:
            kgf_frames += 1
    top_words = sorted(word_counts.items(), key=lambda kv: -kv[1])[:25]
    return {
        "sampled_frames": len(frames),
        "frames_with_text_ratio": round(len(texts) / max(1, len(frames)), 3),
        "frames_with_brand_watermark_ratio": round(kgf_frames / max(1, len(frames)), 3),
        "top_words": top_words,
        "sample_texts": texts[:40],
    }


def visual_profile(video, cuts):
    W, H = 64, 114
    p = subprocess.run([FFMPEG, "-v", "error", "-i", str(video), "-vf", f"fps=10,scale={W}:{H}:flags=area",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=300)
    arr = np.frombuffer(p.stdout, dtype=np.uint8)
    n = len(arr) // (W * H * 3)
    if n < 5:
        return {"error": "could not decode frames"}
    arr = arr[: n * W * H * 3].reshape(n, H, W, 3).astype(np.float32) / 255.0
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    lum_mean = lum.reshape(n, -1).mean(axis=1)
    lum_std = lum.reshape(n, -1).std(axis=1)
    mx = arr.max(axis=3)
    mn = arr.min(axis=3)
    sat = (mx - mn) / (mx + 1e-5)
    sat_mean = sat.reshape(n, -1).mean(axis=1)
    white_frac = (mn > 0.90).reshape(n, -1).mean(axis=1)
    black_frac = (mx < 0.06).reshape(n, -1).mean(axis=1)
    gray = lum
    diff = np.abs(np.diff(gray, axis=0)).reshape(n - 1, -1).mean(axis=1)
    diff = np.concatenate([[0.0], diff])

    # cuts from scenedetect -> sample indices to exclude from motion stats
    cut_times = [c["start"] for c in (cuts or []) if c["start"] > 0.1]
    cut_idx = set()
    for t in cut_times:
        ci = int(round(t * 10))
        for k in range(max(0, ci - 1), min(n, ci + 2)):
            cut_idx.add(k)

    # optical flow: zoom / pan / motion energy
    xs, ys = np.meshgrid(np.linspace(-1, 1, W), np.linspace(-1, 1, H))
    xs = xs.astype(np.float32).ravel()
    ys = ys.astype(np.float32).ravel()
    A = np.stack([np.ones_like(xs), xs, ys], axis=1)
    zoom = np.zeros(n, dtype=np.float32)
    pan = np.zeros(n, dtype=np.float32)
    motion = np.zeros(n, dtype=np.float32)
    prev = (gray[0] * 255).astype(np.uint8)
    for i in range(1, n):
        cur = (gray[i] * 255).astype(np.uint8)
        flow = cv2.calcOpticalFlowFarneback(prev, cur, None, 0.5, 2, 11, 2, 5, 1.1, 0)
        fx = flow[..., 0].ravel()
        fy = flow[..., 1].ravel()
        # robust affine fit
        try:
            coef_x, *_ = np.linalg.lstsq(A, fx, rcond=None)
            coef_y, *_ = np.linalg.lstsq(A, fy, rcond=None)
            zoom[i] = ((coef_x[1] + coef_y[2]) / 2.0) * 10.0  # scale change per second
            pan[i] = (abs(coef_x[0]) + abs(coef_y[0])) * 10.0 / W
            motion[i] = float(np.mean(np.sqrt(fx * fx + fy * fy))) * 10.0 / W
        except Exception:  # noqa: BLE001
            pass
        prev = cur

    valid = np.ones(n, dtype=bool)
    for ci in cut_idx:
        if 0 <= ci < n:
            valid[ci] = False

    def med(a):
        a = np.asarray([v for v, ok in zip(a, valid) if ok], dtype=np.float32)
        return float(np.median(a)) if len(a) else 0.0

    # flashes: luma jump vs local median
    flash_events = []
    for i in range(2, n - 2):
        lo, hi = max(0, i - 12), min(n, i + 13)
        local = np.delete(lum_mean[lo:hi], i - lo)
        base = float(np.median(local)) if len(local) else lum_mean[i]
        if lum_mean[i] - base > 0.11 and white_frac[i] > 0.015:
            if not flash_events or i / 10.0 - flash_events[-1] > 0.5:
                flash_events.append(round(i / 10.0, 2))

    # zoom punch candidates: strong positive zoom rate
    z_valid = zoom.copy()
    z_valid[~valid] = 0
    z_med = med(z_valid)
    z_mad = float(np.median(np.abs([v - z_med for v, ok in zip(z_valid, valid) if ok]))) if valid.any() else 0.0
    z_thr = max(0.35, z_med + 5 * max(z_mad, 0.01))
    zoom_events = []
    for i in range(1, n - 1):
        if not valid[i]:
            continue
        if z_valid[i] > z_thr and z_valid[i] >= z_valid[i - 1] and z_valid[i] >= z_valid[i + 1]:
            if not zoom_events or i / 10.0 - zoom_events[-1] > 0.4:
                zoom_events.append(round(i / 10.0, 2))

    # motion speed-change candidates (ramps): sudden shift in smoothed motion
    sm = np.convolve(motion, np.ones(5) / 5, mode="same")
    valid_m = [v for v, ok in zip(sm, valid) if ok]
    m_med = float(np.median(valid_m)) if valid_m else 0.0
    ramp_events = []
    for i in range(5, n - 5):
        if not valid[i]:
            continue
        before = float(np.mean(sm[i - 5:i]))
        after = float(np.mean(sm[i:i + 5]))
        if before > 0.02 and after / (before + 1e-6) > 3.0 and after > max(0.12, 2.5 * m_med):
            if not ramp_events or i / 10.0 - ramp_events[-1] > 0.6:
                ramp_events.append(round(i / 10.0, 2))

    # color: R/B ratio and cast
    rb = float(np.mean(r) / (np.mean(b) + 1e-6))
    gb = float(np.mean(g) / (np.mean(b) + 1e-6))
    hsv = cv2.cvtColor((arr[: min(n, 60)] * 255).astype(np.uint8).reshape(-1, H, W, 3)[0], cv2.COLOR_RGB2HSV)
    # overall color stats from numpy
    res = {
        "luma_mean": float(np.mean(lum)),
        "contrast_mean": float(np.mean(lum_std)),
        "saturation_mean": float(np.mean(sat)),
        "r_b_ratio": rb,
        "g_b_ratio": gb,
        "white_flash_frames_ratio": float(np.mean(white_frac > 0.02)),
        "black_frames_ratio": float(np.mean(black_frac > 0.6)),
        "motion_mean": med(motion),
        "motion_p95": float(np.percentile([v for v, ok in zip(motion, valid) if ok], 95)) if valid.any() else 0.0,
        "zoom_rate_median_per_sec": z_med,
        "zoom_rate_p95_per_sec": float(np.percentile([v for v, ok in zip(z_valid, valid) if ok], 95)) if valid.any() else 0.0,
        "zoom_rate_max_per_sec": float(np.max(z_valid)),
        "pan_mean_width_per_sec": med(pan),
        "frame_diff_mean": float(np.mean(diff)),
        "frame_diff_p95": float(np.percentile(diff, 95)),
        "flash_events": flash_events,
        "flash_count": len(flash_events),
        "zoom_punch_threshold": z_thr,
        "zoom_punch_events": zoom_events,
        "zoom_punch_count": len(zoom_events),
        "motion_speed_change_events": ramp_events,
        "motion_speed_change_count": len(ramp_events),
        "opening3_motion": float(np.mean(motion[:30])) if n >= 30 else float(np.mean(motion)),
        "opening3_luma": float(np.mean(lum_mean[:30])) if n >= 30 else float(np.mean(lum_mean)),
        "opening3_frame_diff": float(np.mean(diff[:30])) if n >= 30 else float(np.mean(diff)),
        "opening3_zoom_max": float(np.max(z_valid[:30])) if n >= 30 else float(np.max(z_valid)),
    }
    # opening 3 s cut count
    res["opening3_cuts"] = int(sum(1 for t in cut_times if t <= 3.0))
    res["duration_sampled"] = round(n / 10.0, 2)
    # raw series at 1 s resolution for JSON (optional compact)
    res["series_1s"] = {
        "t": [round(i / 10.0, 1) for i in range(0, n, 10)],
        "luma": [round(float(lum_mean[i]), 3) for i in range(0, n, 10)],
        "motion": [round(float(np.mean(motion[i:i + 10])), 4) for i in range(0, n, 10)],
        "zoom": [round(float(np.mean(zoom[i:i + 10])), 4) for i in range(0, n, 10)],
        "rms": None,
    }
    return res


def profile_stats_from_audio(res, video):
    pass


def analyze_video(meta, listing, video_path, work, out_dir, do_ocr=True):
    vid = meta["id"]
    res = {"id": vid}
    for k in ("title", "description", "tags", "view_count", "like_count", "comment_count", "duration",
              "upload_date", "timestamp", "categories", "channel_follower_count", "webpage_url", "metadata_source"):
        res[k] = meta.get(k)
    res["title"] = res.get("title") or listing.get("title") or ""
    res["views_display"] = listing.get("views")
    res["views_listing"] = listing.get("views_display")
    if res.get("view_count") is None:
        res["view_count"] = listing.get("views_display")
    # stream info
    probe = ffprobe_json(video_path)
    vstream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), {})
    astream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), {})
    res["probe"] = {
        "width": vstream.get("width"), "height": vstream.get("height"),
        "r_frame_rate": vstream.get("r_frame_rate"), "avg_frame_rate": vstream.get("avg_frame_rate"),
        "vcodec": vstream.get("codec_name"), "acodec": astream.get("codec_name"),
        "bit_rate": probe.get("format", {}).get("bit_rate"),
        "size_bytes": probe.get("format", {}).get("size"),
    }
    try:
        num, den = (vstream.get("avg_frame_rate") or "0/1").split("/")
        res["fps"] = round(float(num) / float(den), 2) if float(den) else None
    except Exception:  # noqa: BLE001
        res["fps"] = None
    res["duration"] = res.get("duration") or (round(float(probe.get("format", {}).get("duration", 0) or 0), 2))

    # frames
    frames_dir = Path(work) / vid / "frames"
    frames, ferr = extract_frames(video_path, frames_dir, fps=2, width=180, height=320)
    res["frame_count_05s"] = len(frames)
    sheet_dir = Path(out_dir) / "contact_sheets"
    pages = sheet_pages(frames, sheet_dir, f"{vid}", cols=8, rows=5, tw=108, th=192, step=0.5)
    res["contact_pages"] = pages
    res["overview"] = build_overview(frames, Path(out_dir) / "overviews" / f"{vid}.jpg", step_secs=1.0)

    # cuts
    cuts, cut_method = detect_cuts_scenedetect(video_path)
    if cuts is None:
        # fallback: use frame diff peaks computed later — placeholder
        cuts = []
    cut_times = [c["start"] for c in cuts]
    res["cuts"] = cuts
    res["cut_method"] = cut_method
    res["cut_count"] = len(cut_times)
    res["cuts_per_min"] = round(len(cut_times) / max(1e-6, float(res["duration"] or 1)) * 60.0, 2)
    if cuts:
        lens = [c["end"] - c["start"] for c in cuts]
        res["avg_shot_len_s"] = round(float(np.mean(lens)), 2)
    else:
        res["avg_shot_len_s"] = res["duration"]

    # visual
    vis = visual_profile(video_path, cuts)
    au = audio_profile(video_path)
    res.update({k: v for k, v in vis.items() if k != "series_1s"})
    res.update(au)
    if vis.get("series_1s") and au.get("audio_rms_mean") is not None:
        pass
    if do_ocr:
        res["ocr"] = ocr_profile(video_path, Path(work) / vid, res["duration"])
    # title patterns
    title = res["title"] or ""
    desc = res.get("description") or ""
    res["title_len"] = len(title)
    res["hashtags"] = [h.lower() for h in re.findall(r"#\S+", title + " " + desc)]
    res["hashtag_count"] = len(res["hashtags"])
    res["has_kgf_brand"] = bool(re.search(r"kgf\s*1?\s*edits?", title, re.I))
    res["has_best_scene"] = bool(re.search(r"best scene", title, re.I))
    res["has_drama_word"] = bool(re.search(r"drama|sereal|serial", title, re.I))
    res["emoji_count"] = len(re.findall(
        "[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]", title))
    return res


def rank_corr(a, b):
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    if len(a) < 3 or np.std(a) == 0 or np.std(b) == 0:
        return 0.0
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    return float(np.corrcoef(ra, rb)[0, 1])


def safe_float(v, default=None):
    try:
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return default
        return float(v)
    except Exception:  # noqa: BLE001
        return default


def build_report(rows, about, out_dir, listing, started):
    out = Path(out_dir)
    rows = sorted(rows, key=lambda r: r.get("view_count") or 0, reverse=True)
    features = [
        "duration", "cut_count", "cuts_per_min", "avg_shot_len_s", "flash_count", "zoom_punch_count",
        "motion_speed_change_count", "motion_mean", "opening3_motion", "opening3_frame_diff",
        "luma_mean", "contrast_mean", "saturation_mean", "r_b_ratio", "white_flash_frames_ratio",
        "audio_rms_mean", "opening3_rms", "lufs_integrated", "beat_strength", "tempo_bpm",
        "spectral_flatness_median", "hashtag_count", "title_len", "emoji_count",
    ]
    lv = [math.log10(max(1, r.get("view_count") or 1)) for r in rows]
    corr = []
    for f in features:
        vals = [safe_float(r.get(f)) for r in rows]
        pairs = [(v, l) for v, l in zip(vals, lv) if v is not None]
        if len(pairs) >= 6:
            c = rank_corr([p[0] for p in pairs], [p[1] for p in pairs])
            corr.append({"feature": f, "spearman_with_log_views": round(c, 3), "n": len(pairs)})
    corr.sort(key=lambda x: -abs(x["spearman_with_log_views"]))
    top = rows[:4]
    rest = rows[4:]

    def med(rs, f):
        vals = [safe_float(r.get(f)) for r in rs]
        vals = [v for v in vals if v is not None]
        return round(float(np.median(vals)), 3) if vals else None

    medians = {}
    for f in features:
        medians[f] = {"top4_median": med(top, f), "rest_median": med(rest, f)}
    all_hashtags = {}
    for r in rows:
        for h in r.get("hashtags", []):
            all_hashtags[h] = all_hashtags.get(h, 0) + 1
    top_hashtags = sorted(all_hashtags.items(), key=lambda kv: -kv[1])[:15]

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "started_at": started,
        "channel": {"handle": f"@{CHANNEL_HANDLE}", "shorts_url": CHANNEL_SHORTS_URL, **about,
                    "listing_count": len(listing)},
        "video_count": len(rows),
        "total_views_listed": sum((r.get("view_count") or 0) for r in rows),
        "rows": rows,
        "correlations": corr,
        "top4_vs_rest_medians": medians,
        "top_hashtags": top_hashtags,
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # CSV
    cols = ["id", "upload_date", "title", "duration", "view_count", "like_count", "comment_count", "fps",
            "cut_count", "cuts_per_min", "avg_shot_len_s", "flash_count", "zoom_punch_count",
            "motion_speed_change_count", "motion_mean", "opening3_motion", "luma_mean", "contrast_mean",
            "saturation_mean", "r_b_ratio", "audio_rms_mean", "opening3_rms", "lufs_integrated",
            "beat_strength", "tempo_bpm", "hashtag_count", "title_len", "emoji_count"]
    def csv_escape(v):
        s = "" if v is None else str(v)
        return '"' + s.replace('"', '""') + '"' if any(c in s for c in ',"\n') else s
    with open(out / "summary.csv", "w", encoding="utf-8", newline="") as f:
        f.write(",".join(cols) + "\n")
        for r in rows:
            f.write(",".join(csv_escape(r.get(c)) for c in cols) + "\n")

    # Markdown
    md = []
    md.append("# @kgf1edit channel study\n")
    md.append(f"Generated {report['generated_at']} inside GitHub Actions.\n")
    md.append("Method: metadata from the public channel and Shorts pages; visual frames from YouTube "
              "storyboards (~1 s cadence, 101x180 tiles). Video/audio streams are blocked for this "
              "datacenter IP, so audio, BPM and high-rate motion metrics are not measured.\n")
    md.append("## Channel snapshot\n")
    md.append(f"- Handle: @{CHANNEL_HANDLE} ({CHANNEL_SHORTS_URL})")
    md.append(f"- Subscribers: {about.get('subscriberCountText')}")
    md.append(f"- Total views: {about.get('viewCountText')}")
    md.append(f"- Videos: {about.get('videoCountText')}")
    md.append(f"- Joined: {about.get('joinedDateText')}")
    md.append(f"- Shorts pulled: {len(rows)} (newest first by upload date in table below is not sorted; table below is by views)\n")
    md.append("## Uploads ranked by views\n")
    md.append("| Rank | Date | Title | Dur (s) | Views | Likes | Cuts | Cuts/min | Flash | Zoom | Ramps | Motion | LUFS | BPM |")
    md.append("|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for i, r in enumerate(rows, 1):
        t = (r.get("title") or "").replace("|", " ")[:70]
        md.append(f"| {i} | {r.get('upload_date')} | {t} | {r.get('duration')} | {r.get('view_count')} | "
                  f"{r.get('like_count')} | {r.get('cut_count')} | {r.get('cuts_per_min')} | {r.get('flash_count')} | "
                  f"{r.get('zoom_punch_count')} | {r.get('motion_speed_change_count')} | {safe_float(r.get('motion_mean'), 0):.4f} | "
                  f"{r.get('lufs_integrated')} | {r.get('tempo_bpm')} |")
    md.append("\n## Upload order (newest first)\n")
    for i, r in enumerate(sorted(rows, key=lambda x: x.get("upload_date") or "", reverse=True), 1):
        md.append(f"{i}. {r.get('upload_date')} — {r.get('duration')}s — {r.get('view_count')} views — {r.get('title')}")
    md.append("\n## Feature correlation with log(views) (Spearman)\n")
    md.append("| Feature | rho | n |")
    md.append("|---|---:|---:|")
    for c in corr[:20]:
        md.append(f"| {c['feature']} | {c['spearman_with_log_views']} | {c['n']} |")
    md.append("\n## Top 4 outliers vs the rest (medians)\n")
    md.append("| Feature | Top 4 | Rest |")
    md.append("|---|---:|---:|")
    for f in features:
        md.append(f"| {f} | {medians[f]['top4_median']} | {medians[f]['rest_median']} |")
    md.append("\n## Title / description patterns\n")
    md.append(f"- Top hashtags: {', '.join(f'{h} ({n})' for h, n in top_hashtags)}")
    for r in sorted(rows, key=lambda x: x.get("view_count") or 0, reverse=True)[:4]:
        md.append(f"- Top outlier: **{int(r.get('view_count') or 0):,} views**, {r.get('duration')}s — {r.get('title')}")
    md.append("\n## Per-video notes\n")
    for r in sorted(rows, key=lambda x: x.get("upload_date") or "", reverse=True):
        md.append(f"### {r['id']} — {r.get('title')}")
        md.append(f"- Views: {r.get('view_count')}, likes: {r.get('like_count')}, comments: {r.get('comment_count')}, duration: {r.get('duration')}s, fps: {r.get('fps')}, size: {r.get('probe', {}).get('width')}x{r.get('probe', {}).get('height')}")
        md.append(f"- Cuts: {r.get('cut_count')} ({r.get('cuts_per_min')}/min), avg shot {r.get('avg_shot_len_s')}s; cuts at {[c['start'] for c in (r.get('cuts') or [])][:30]}")
        md.append(f"- Flash events: {r.get('flash_count')} {r.get('flash_events')}; zoom punch candidates: {r.get('zoom_punch_count')} {r.get('zoom_punch_events')}; motion speed changes: {r.get('motion_speed_change_count')} {r.get('motion_speed_change_events')}")
        md.append(f"- Look: luma {safe_float(r.get('luma_mean'),0):.3f}, contrast {safe_float(r.get('contrast_mean'),0):.3f}, sat {safe_float(r.get('saturation_mean'),0):.3f}, R/B {safe_float(r.get('r_b_ratio'),0):.3f}, white-flash frames {safe_float(r.get('white_flash_frames_ratio'),0):.4f}")
        md.append(f"- Audio: RMS {safe_float(r.get('audio_rms_mean'),0):.4f}, LUFS {r.get('lufs_integrated')}, true peak {r.get('lufs_true_peak')}, beat strength {r.get('beat_strength')}, BPM {r.get('tempo_bpm')}, flatness {r.get('spectral_flatness_median')}")
        md.append(f"- Structure: first 3s cuts {r.get('opening3_cuts')}, motion {safe_float(r.get('opening3_motion'),0):.4f}, frame diff {safe_float(r.get('opening3_frame_diff'),0):.4f}, zoom max {safe_float(r.get('opening3_zoom_max'),0):.2f}/s")
        if r.get("ocr"):
            o = r["ocr"]
            md.append(f"- OCR: text in {o.get('frames_with_text_ratio')} of sampled frames; brand/watermark in {o.get('frames_with_brand_watermark_ratio')}; words {o.get('top_words', [])[:12]}")
        md.append(f"- Contact sheets: `contact_sheets/{r['contact_pages'][0] if r.get('contact_pages') else ''}` ...; overview: `overviews/{r.get('overview')}`")
        md.append("")
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")

    # top thumbnail sheet
    try:
        imgs = []
        for r in rows:
            p = Path(out_dir) / "thumbs" / f"{r['id']}.jpg"
            if p.exists():
                imgs.append((r, Image.open(p).convert("RGB")))
        if imgs:
            font = ImageFont.truetype(FONT_PATH, 16) if FONT_PATH else ImageFont.load_default()
            cw, ch = 384, 216
            cols = 3
            rws = math.ceil(len(imgs) / cols)
            sheet = Image.new("RGB", (cols * cw, rws * (ch + 44)), (16, 16, 16))
            d = ImageDraw.Draw(sheet)
            for i, (r, im) in enumerate(imgs):
                x = (i % cols) * cw
                y = (i // cols) * (ch + 44)
                sheet.paste(im.resize((cw, ch), Image.Resampling.LANCZOS), (x, y))
                d.text((x + 6, y + ch + 4), f"{int(r.get('view_count') or 0):,} views | {r.get('duration')}s", font=font, fill=(255, 235, 80))
                d.text((x + 6, y + ch + 23), (r.get("title") or "")[:55], font=font, fill=(235, 235, 235))
            sheet.save(Path(out_dir) / "thumbs_contact.jpg", quality=82, optimize=True)
    except Exception as e:  # noqa: BLE001
        log("thumb sheet error", e)
    return report


def parse_storyboard_spec(pr):
    sb = (pr.get("storyboards") or {}).get("playerStoryboardSpecRenderer") or {}
    spec = sb.get("spec")
    if not spec:
        return None, None
    parts = spec.split("|")
    base = parts[0]
    levels = []
    for i, lvl in enumerate(parts[1:]):
        f = lvl.split("#")
        if len(f) < 8:
            continue
        try:
            w, h, total, cols, rows = int(f[0]), int(f[1]), int(f[2]), int(f[3]), int(f[4])
        except Exception:  # noqa: BLE001
            continue
        levels.append({"index": i, "width": w, "height": h, "frames": total,
                       "cols": cols, "rows": rows, "pattern": f[6], "sigh": f[7]})
    if not levels:
        return None, None
    vertical = [l for l in levels if l["height"] >= l["width"]]
    best = max(vertical or levels, key=lambda l: (l["width"] * l["height"], l["frames"]))
    return base, best


def fetch_storyboard_frames(pr, vid, work):
    base, lv = parse_storyboard_spec(pr)
    if not lv:
        return None, "no storyboard spec in player response"
    per = lv["cols"] * lv["rows"]
    nsheets = max(1, math.ceil(lv["frames"] / per))
    outdir = Path(work) / vid / "frames"
    outdir.mkdir(parents=True, exist_ok=True)
    frames = []
    idx = 0
    for s in range(nsheets):
        name = "default" if lv["pattern"] == "default" else lv["pattern"].replace("$M", str(s))
        url = base.replace("$L", str(lv["index"])).replace("$N", name)
        url += ("&" if "?" in url else "?") + "sigh=" + lv["sigh"]
        data = http_get(url, timeout=45)
        img = Image.open(io.BytesIO(data)).convert("RGB")
        for r in range(lv["rows"]):
            for c in range(lv["cols"]):
                if idx >= lv["frames"]:
                    break
                tile = img.crop((c * lv["width"], r * lv["height"],
                                 (c + 1) * lv["width"], (r + 1) * lv["height"]))
                fp = outdir / f"f_{idx:05d}.jpg"
                tile.save(fp, quality=90)
                frames.append(fp)
                idx += 1
    return {"level": lv, "frames": frames}, None


def build_overview_storyboard(frames, out_path, step_secs):
    cols = 10
    tw, th = 126, 224
    rows = max(1, math.ceil(len(frames) / cols))
    sheet = Image.new("RGB", (cols * tw, rows * th), (12, 12, 12))
    d = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(FONT_PATH, 12) if FONT_PATH else ImageFont.load_default()
    for i, fp in enumerate(frames):
        try:
            im = Image.open(fp).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        except Exception:  # noqa: BLE001
            continue
        x, y = (i % cols) * tw, (i // cols) * th
        sheet.paste(im, (x, y))
        t = i * step_secs
        label = f"{int(t // 60):02d}:{t % 60:04.1f}"
        d.rectangle([x, y, x + 54, y + 15], fill=(0, 0, 0))
        d.text((x + 3, y + 1), label, font=font, fill=(255, 235, 80))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=80, optimize=True)
    return Path(out_path).name


def analyze_storyboard_video(meta, listing, pr, work, out_dir):
    """Visual study from YouTube storyboard frames (~1 s cadence, 101x180 tiles)."""
    vid = meta["id"]
    res = {"id": vid}
    for k in ("title", "description", "tags", "view_count", "like_count", "comment_count", "duration",
              "upload_date", "timestamp", "categories", "channel_follower_count", "webpage_url", "metadata_source"):
        res[k] = meta.get(k)
    res["title"] = res.get("title") or listing.get("title") or ""
    if res.get("view_count") is None:
        res["view_count"] = listing.get("views_display")
    res["frame_source"] = "youtube_storyboards"
    sb, err = fetch_storyboard_frames(pr, vid, work)
    if err:
        raise RuntimeError(err)
    frames = sb["frames"]
    lv = sb["level"]
    total = max(1, lv["frames"])
    duration = float(res.get("duration") or 0) or float(total)
    step = duration / total
    res["duration"] = round(duration, 2)
    res["frame_step_s"] = round(step, 3)
    res["probe"] = {"width": lv["width"], "height": lv["height"],
                    "note": "storyboard tile resolution; source Short is vertical ~1080x1920"}
    res["fps"] = None
    res["frame_count_05s"] = None
    spec = parse_storyboard_spec(pr)[1] or {}
    res["storyboard"] = {"level": lv["index"], "tile": f"{lv['width']}x{lv['height']}",
                         "frames": lv["frames"], "grid": f"{lv['cols']}x{lv['rows']}",
                         "duration_s": round(duration, 2), "cadence_s": round(step, 3)}
    sheet_dir = Path(out_dir) / "contact_sheets"
    pages = sheet_pages(frames, sheet_dir, f"{vid}", cols=8, rows=5, tw=110, th=196,
                        start=0.0, step=step)
    res["contact_pages"] = pages
    res["overview"] = build_overview_storyboard(frames, Path(out_dir) / "overviews" / f"{vid}.jpg", step)

    # load frames as numpy at native tile size
    w, h = lv["width"], lv["height"]
    arrs = []
    for fp in frames:
        try:
            arrs.append(np.asarray(Image.open(fp).convert("RGB").resize((w, h)), dtype=np.float32) / 255.0)
        except Exception:  # noqa: BLE001
            pass
    if not arrs:
        raise RuntimeError("no storyboard frames decoded")
    arr = np.stack(arrs)
    n = len(arr)
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    lum_mean = lum.reshape(n, -1).mean(axis=1)
    lum_std = lum.reshape(n, -1).std(axis=1)
    mx = arr.max(axis=3)
    mn = arr.min(axis=3)
    sat = (mx - mn) / (mx + 1e-5)
    white_frac = (mn > 0.90).reshape(n, -1).mean(axis=1)
    black_frac = (mx < 0.06).reshape(n, -1).mean(axis=1)
    diff = np.abs(np.diff(lum, axis=0)).reshape(n - 1, -1).mean(axis=1)
    diff = np.concatenate([[0.0], diff])
    med_d = float(np.median(diff[1:])) if n > 1 else 0.0
    mad_d = float(np.median(np.abs(diff[1:] - med_d))) if n > 1 else 0.0
    thr = max(0.05, med_d + 5.0 * max(mad_d, 0.008))
    cut_idx = []
    for i in range(1, n - 1):
        if diff[i] > thr and diff[i] >= diff[i - 1] and diff[i] >= diff[i + 1]:
            if not cut_idx or i - cut_idx[-1] > 1:
                cut_idx.append(i)
    cuts = [round(i * step, 2) for i in cut_idx]
    lens = []
    for a, bb in zip([0.0] + cuts, cuts + [duration]):
        lens.append(max(0.0, bb - a))
    res["cuts"] = [{"start": round(i * step, 2)} for i in cut_idx]
    res["cut_method"] = "storyboard_frame_diff"
    res["cut_count"] = len(cut_idx)
    res["cuts_per_min"] = round(len(cut_idx) / max(1e-6, duration) * 60.0, 2)
    res["avg_shot_len_s"] = round(float(np.mean(lens)), 2) if lens else duration

    # black bar detection (static bars top/bottom)
    row_luma = lum.mean(axis=(0, 2))
    top_rows = 0
    for y in range(h):
        if row_luma[y] < 0.045:
            top_rows += 1
        else:
            break
    bot_rows = 0
    for y in range(h - 1, -1, -1):
        if row_luma[y] < 0.045:
            bot_rows += 1
        else:
            break
    res["top_black_bar_frac"] = round(top_rows / h, 3)
    res["bottom_black_bar_frac"] = round(bot_rows / h, 3)
    res["content_height_frac"] = round(1.0 - (top_rows + bot_rows) / h, 3)

    # flash-like white frames
    flash_idx = []
    for i in range(1, n):
        if lum_mean[i] - lum_mean[i - 1] > 0.10 and white_frac[i] > 0.02:
            flash_idx.append(i)
    flash_times = [round(i * step, 2) for i in flash_idx]

    res.update({
        "luma_mean": float(np.mean(lum)),
        "contrast_mean": float(np.mean(lum_std)),
        "saturation_mean": float(np.mean(sat)),
        "r_b_ratio": float(np.mean(r) / (np.mean(b) + 1e-6)),
        "g_b_ratio": float(np.mean(g) / (np.mean(b) + 1e-6)),
        "white_flash_frames_ratio": float(np.mean(white_frac > 0.02)),
        "black_frames_ratio": float(np.mean(black_frac > 0.6)),
        "frame_diff_mean": float(np.mean(diff)),
        "frame_diff_p95": float(np.percentile(diff, 95)),
        "frame_diff_cut_threshold": round(float(thr), 4),
        "flash_events": flash_times,
        "flash_count": len(flash_times),
        "opening3_motion": float(np.mean(diff[:min(n, max(2, int(round(3.0 / step))))])),
        "opening3_frame_diff": float(np.mean(diff[:min(n, max(2, int(round(3.0 / step))))])),
        "opening3_luma": float(np.mean(lum_mean[:min(n, max(2, int(round(3.0 / step))))])),
        "opening3_cuts": int(sum(1 for c in cuts if c <= 3.0)),
        "duration_sampled": round(n * step, 2),
        # audio / motion unavailable from storyboards
        "audio_note": "audio not measured: datacenter IP media streams are blocked",
    })

    title = res["title"] or ""
    desc = res.get("description") or ""
    res["title_len"] = len(title)
    res["hashtags"] = [h.lower() for h in re.findall(r"#\S+", title + " " + desc)]
    res["hashtag_count"] = len(res["hashtags"])
    res["has_kgf_brand"] = bool(re.search(r"kgf\s*1?\s*edits?", title, re.I))
    res["has_best_scene"] = bool(re.search(r"best scene", title, re.I))
    res["has_drama_word"] = bool(re.search(r"drama|sereal|serial", title, re.I))
    res["emoji_count"] = len(re.findall("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]", title))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="study/results")
    ap.add_argument("--work", default="study_work")
    ap.add_argument("--limit", type=int, default=16)
    ap.add_argument("--no-ocr", action="store_true")
    args = ap.parse_args()
    out_dir = Path(args.out)
    work = Path(args.work)
    out_dir.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    (out_dir / "thumbs").mkdir(exist_ok=True)
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    log("[1/6] channel listing + about")
    listing = fetch_channel_listing()
    log("listing items:", len(listing))
    about = fetch_about()
    log("about:", json.dumps(about, ensure_ascii=False)[:400])
    for key, fname in (("avatar_url", "channel_avatar.jpg"), ("banner_url", "channel_banner.jpg")):
        try:
            if about.get(key):
                (out_dir / fname).write_bytes(http_get(about[key], timeout=60))
                log("saved", fname)
        except Exception as e:  # noqa: BLE001
            log("branding download failed", key, e)

    # newest first from listing order; limit
    items = listing[: args.limit]
    log("[2/6] metadata")
    metas = []
    for i, it in enumerate(items, 1):
        meta = get_video_metadata(it["id"], it)
        metas.append(meta)
        log(f"  meta {i}/{len(items)} {it['id']} views={meta.get('view_count')} dur={meta.get('duration')} src={meta.get('metadata_source') or ('ERR ' + str(meta.get('metadata_error')))} title={(meta.get('title') or '')[:50]}")
        # thumbnail
        try:
            (out_dir / "thumbs" / f"{it['id']}.jpg").write_bytes(
                http_get(f"https://i.ytimg.com/vi/{it['id']}/maxresdefault.jpg", timeout=30))
        except Exception:  # noqa: BLE001
            try:
                (out_dir / "thumbs" / f"{it['id']}.jpg").write_bytes(
                    http_get(f"https://i.ytimg.com/vi/{it['id']}/hqdefault.jpg", timeout=30))
            except Exception:  # noqa: BLE001
                pass

    log("[3/6] storyboard frames + visual analysis")
    rows = []
    for i, (meta, it) in enumerate(zip(metas, items), 1):
        vid = it["id"]
        pr, err = fetch_player(vid, retries=2)
        if not pr:
            log(f"  video {i}/{len(items)} {vid} page=FAIL {str(err)[-120:]}")
            rows.append({**{k: meta.get(k) for k in ("id", "title", "description", "tags", "view_count", "like_count", "comment_count", "duration", "upload_date", "timestamp", "metadata_source")},
                         "download_error": f"page fetch failed: {err}"})
            continue
        try:
            t0 = time.time()
            r = analyze_storyboard_video(meta, it, pr, work, out_dir)
            rows.append(r)
            log(f"    analyzed {vid} in {time.time()-t0:.1f}s: frames={r.get('storyboard', {}).get('frames')} "
                f"step={r.get('frame_step_s')}s cuts~{r.get('cut_count')} bars={r.get('top_black_bar_frac')}/{r.get('bottom_black_bar_frac')} "
                f"luma={r.get('luma_mean', 0):.3f} sat={r.get('saturation_mean', 0):.3f}")
        except Exception as e:  # noqa: BLE001
            import traceback
            log("    ANALYSIS ERROR", vid, e)
            traceback.print_exc()
            rows.append({**{k: meta.get(k) for k in ("id", "title", "description", "tags", "view_count", "like_count", "comment_count", "duration", "upload_date", "timestamp", "metadata_source")},
                         "analysis_error": f"{type(e).__name__}: {e}"})

    log("[4/6] report")
    report = build_report(rows, about, out_dir, listing, started)
    # also keep raw listing for debugging
    (out_dir / "listing.json").write_text(json.dumps(listing, ensure_ascii=False, indent=2), encoding="utf-8")
    log("[5/6] done. rows:", len(rows), "total listed views:", report["total_views_listed"])
    log("[6/6] results in", out_dir)


if __name__ == "__main__":
    import cv2  # imported late so --help works
    main()
