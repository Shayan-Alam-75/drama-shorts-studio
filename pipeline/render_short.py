"""Render a 1080x1920 30fps Short in the studied @kgf1edit style."""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from .common import ROOT, log
from .config import BRAND_NAME, TAGLINE

FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
FFPROBE = shutil.which("ffprobe") or "ffprobe"
FONT_BLACK = ROOT / "assets" / "fonts" / "Poppins-Black.ttf"
FONT_BOLD_CANDS = [
    ROOT / "assets" / "fonts" / "Poppins-Bold.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    FONT_BLACK,
]
FONT_BOLD = next((p for p in FONT_BOLD_CANDS if Path(p).exists()), FONT_BLACK)
WHITE = (255, 255, 255)
AMBER = (255, 190, 30)
RED = (255, 48, 72)
MAX_SAFE_DURATION = 58.0  # Shorts over 60 s with a claim are blocked globally.


def _run(cmd, timeout=1800, check=True):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                       encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        tail = ((p.stderr or "") + "\n" + (p.stdout or ""))[-2500:]
        raise RuntimeError(f"Command failed ({p.returncode}): {' '.join(map(str, cmd[:8]))}\n{tail}")
    return p


def probe(path):
    p = _run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=60)
    data = json.loads(p.stdout or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), {})
    fps = 0.0
    try:
        num, den = (v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1").split("/")
        fps = float(num) / float(den) if float(den) else 0.0
    except Exception:  # noqa: BLE001
        pass
    try:
        duration = float(data.get("format", {}).get("duration") or v.get("duration") or 0)
    except Exception:  # noqa: BLE001
        duration = 0.0
    return {
        "width": v.get("width"), "height": v.get("height"), "fps": round(fps, 3),
        "duration": round(duration, 2), "vcodec": v.get("codec_name"), "acodec": a.get("codec_name"),
        "has_audio": bool(a), "has_video": bool(v),
        "bit_rate": data.get("format", {}).get("bit_rate"),
        "size_bytes": int(data.get("format", {}).get("size") or 0),
    }


def audio_mean_volume(path):
    p = _run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-map", "0:a:0",
              "-af", "volumedetect", "-f", "null", "-"], timeout=600)
    m = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", p.stderr or "")
    return float(m.group(1)) if m else None


def _esc(text):
    return (str(text).replace("\\", "\\\\").replace(":", "\\:")
            .replace("'", "\\'").replace("%", "\\%"))


def _font(path, size):
    try:
        return ImageFont.truetype(str(path), size)
    except Exception:  # noqa: BLE001
        return ImageFont.load_default()


def _speed(style):
    speed = float(style.get("speed", 1.0) or 1.0)
    return min(1.06, max(0.98, speed))


def build_filters(style, brand, tagline, item):
    width = int(style.get("width", 1080))
    height = int(style.get("height", 1920))
    fps = int(style.get("fps", 30))
    content = style.get("content", {})
    cw = int(content.get("width", 1080))
    ch = int(content.get("height", 1620))
    top = int(content.get("top", 150))
    fx = float(item.get("focus_x", content.get("focus_x", 0.5)))
    fy = float(item.get("focus_y", content.get("focus_y", 0.5)))
    fx = min(1.0, max(0.0, fx))
    fy = min(1.0, max(0.0, fy))
    speed = _speed(style)
    zoom = min(1.20, max(1.0, float(style.get("zoom", 1.0) or 1.0)))

    grade = style.get("grade", {})
    zw = max(cw, int(round(cw * zoom)))
    zh = max(ch, int(round(ch * zoom)))
    vf = []
    if abs(speed - 1.0) > 1e-6:
        vf.append(f"setpts=PTS/{speed:.5f}")
    vf += [
        f"fps={fps}",
        f"scale={zw}:{zh}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={cw}:{ch}:(iw-{cw})*{fx:.4f}:(ih-{ch})*{fy:.4f}",
    ]
    if style.get("mirror", False):
        vf.append("hflip")
    vf.append(f"pad={width}:{height}:0:{top}:black")
    if grade.get("denoise", True):
        vf.append("hqdn3d=1.0:1.0:2.0:2.0")
    vf.append(
        f"eq=contrast={grade.get('contrast', 1.06):.3f}:saturation={grade.get('saturation', 1.08):.3f}:"
        f"brightness={grade.get('brightness', 0.01):.3f}"
    )
    warmth = float(grade.get("warmth", 0.0))
    if warmth > 0:
        vf.append(
            f"colorbalance=rs={warmth:.3f}:gs={warmth * 0.4:.3f}:bs=-{warmth:.3f}:"
            f"rm={warmth:.3f}:gm={warmth * 0.2:.3f}:bm=-{warmth * 0.8:.3f}"
        )
    sharpen = float(grade.get("sharpen", 0.45))
    if sharpen > 0:
        vf.append(f"unsharp=5:5:{sharpen:.2f}:5:5:0.0")

    overlay = style.get("brand_overlay", {})
    main = _esc((brand or BRAND_NAME).upper())
    tag = _esc((tagline or TAGLINE).upper())
    ox = int(overlay.get("x", 44))
    oy = int(overlay.get("y", 40))
    fsize = int(overlay.get("fontsize", 40))
    tsize = int(overlay.get("tagline_size", 18))
    fontfile = _esc(str(FONT_BLACK))
    vf.append(
        f"drawtext=fontfile='{fontfile}':text='{main}':fontcolor=white:fontsize={fsize}:x={ox}:y={oy}:"
        "shadowcolor=black@0.85:shadowx=3:shadowy=3"
    )
    if tag:
        vf.append(
            f"drawtext=fontfile='{fontfile}':text='{tag}':fontcolor=0xFFBE1E:fontsize={tsize}:x={ox + 2}:y={oy + fsize + 6}:"
            "shadowcolor=black@0.85:shadowx=2:shadowy=2"
        )

    cap = style.get("caption_overlay", {}) or {}
    cap_text = str(item.get("hook") or item.get("caption") or "").strip()
    if cap.get("enabled", False) and cap_text:
        ctext = _esc(cap_text.upper()[:46])
        cy = int(cap.get("y", 1500))
        csize = int(cap.get("fontsize", 52))
        cstart = float(cap.get("start", 0.3))
        cend = float(cap.get("end", 4.5))
        vf.append(
            f"drawtext=fontfile='{fontfile}':text='{ctext}':fontcolor=white:fontsize={csize}:"
            f"x=(w-text_w)/2:y={cy}:box=1:boxcolor=black@0.55:boxborderw=18:"
            "shadowcolor=black@0.9:shadowx=3:shadowy=3:"
            f"enable='between(t,{cstart:.2f},{cend:.2f})'"
        )

    audio = style.get("audio", {})
    lufs = float(audio.get("lufs", -14))
    tp = float(audio.get("true_peak", -1.5))
    lra = float(audio.get("lra", 11))
    sr = int(audio.get("sample_rate", 48000))
    af_parts = []
    if abs(speed - 1.0) > 1e-6:
        af_parts.append(f"atempo={speed:.5f}")
    af_parts.append(f"loudnorm=I={lufs}:TP={tp}:LRA={lra}")
    af_parts.append(f"aresample={sr}")
    af = ",".join(af_parts)
    return vf, af


def render_short(src, out_video, out_thumb, item, style, brand=BRAND_NAME, tagline=TAGLINE):
    src = Path(src)
    out_video = Path(out_video)
    out_thumb = Path(out_thumb)
    out_video.parent.mkdir(parents=True, exist_ok=True)
    out_thumb.parent.mkdir(parents=True, exist_ok=True)
    sp = probe(src)
    if not sp["has_video"]:
        raise RuntimeError(f"Source has no video stream: {src}")
    if not sp["has_audio"]:
        raise RuntimeError(f"Source has no audio stream: {src}")
    src_dur = float(sp["duration"] or 0)
    if src_dur < 2:
        raise RuntimeError(f"Source is too short ({src_dur:.1f}s): {src}")

    want = float(item.get("clip_duration") or item.get("duration") or style.get("target_duration", 55))
    max_dur = min(MAX_SAFE_DURATION, float(style.get("max_duration", MAX_SAFE_DURATION)))
    want = min(want, max_dur)
    start = max(0.0, float(item.get("start") or 0))
    if start >= src_dur - 1.0:
        start = 0.0
    speed = _speed(style)
    avail_out = max(0.0, (src_dur - start) / speed)
    clip_len = min(want, avail_out)
    min_dur = float(style.get("min_duration", 8))
    if clip_len < min_dur:
        raise RuntimeError(f"Clip too short after trim ({clip_len:.1f}s < {min_dur}s): {src}")
    clip_len = round(clip_len, 3)
    input_take = clip_len * speed

    vf, af = build_filters(style, brand, tagline, item)
    width = int(style.get("width", 1080))
    height = int(style.get("height", 1920))
    fps = int(style.get("fps", 30))
    audio = style.get("audio", {})
    sr = int(audio.get("sample_rate", 48000))
    abitrate = str(audio.get("bitrate", "192k"))

    filter_complex = f"[0:v]{','.join(vf)}[v];[0:a]{af}[a]"
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-t", f"{input_take:.3f}", "-i", str(src), "-filter_complex", filter_complex,
            "-map", "[v]", "-map", "[a]", "-t", f"{clip_len:.3f}", "-c:v", "libx264",
            "-preset", "medium", "-crf", str(style.get("crf", 20)),
            "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p", "-r", str(fps), "-g", str(fps * 2),
            "-c:a", "aac", "-b:a", abitrate, "-ar", str(sr), "-ac", "2", "-movflags", "+faststart", str(out_video)]
    _run(cmd, timeout=2400)
    op = probe(out_video)
    mean_db = audio_mean_volume(out_video)
    problems = []
    if op["width"] != width or op["height"] != height:
        problems.append(f"dimensions {op['width']}x{op['height']} != {width}x{height}")
    if abs(op["fps"] - fps) > 0.2:
        problems.append(f"fps {op['fps']} != {fps}")
    if op["vcodec"] != "h264":
        problems.append(f"vcodec {op['vcodec']} != h264")
    if not op["has_audio"]:
        problems.append("no audio stream")
    if abs(op["duration"] - clip_len) > 2.0:
        problems.append(f"duration {op['duration']} != {clip_len}")
    if op["duration"] > 59.5:
        problems.append(f"duration {op['duration']} is over the safe 60s limit")
    if mean_db is not None and mean_db < -55.0:
        problems.append(f"audio is silent (mean {mean_db} dB)")
    if problems:
        raise RuntimeError("Rendered short failed validation: " + "; ".join(problems))
    make_thumbnail(out_video, out_thumb, brand, tagline, t=min(max(0.6, clip_len * 0.2), max(0.1, clip_len - 0.5)))
    return {
        "video": op,
        "source": sp,
        "clip_start": round(start, 2),
        "clip_duration": clip_len,
        "audio_mean_db": mean_db,
        "validation": "ok",
        "speed": round(speed, 4),
        "mirror": bool(style.get("mirror", False)),
        "zoom": float(style.get("zoom", 1.0) or 1.0),
        "max_duration_cap": MAX_SAFE_DURATION,
    }


def _cover_resize(img, W, H):
    iw, ih = img.size
    scale = max(W / iw, H / ih)
    nw, nh = int(math.ceil(iw * scale)), int(math.ceil(ih * scale))
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x = (nw - W) // 2
    y = (nh - H) // 2
    return img.crop((x, y, x + W, y + H))


def make_thumbnail(video_path, out_thumb, brand, tagline, t=1.0):
    W, H = 1280, 720
    with tempfile.TemporaryDirectory() as td:
        frame_path = Path(td) / "frame.jpg"
        _run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video_path),
              "-frames:v", "1", "-q:v", "2", str(frame_path)], timeout=120)
        frame = Image.open(frame_path).convert("RGB")
    bg = _cover_resize(frame, W, H).filter(ImageFilter.GaussianBlur(26))
    bg = ImageEnhance.Brightness(bg).enhance(0.55)
    canvas = bg.convert("RGB")
    vig = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-W * 0.2, -H * 0.35, W * 1.2, H * 1.35], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(120))
    dark = Image.new("RGB", (W, H), (4, 5, 12))
    canvas = Image.composite(canvas, dark, vig)

    fg = frame.resize((405, 720), Image.Resampling.LANCZOS)
    x0 = (W - 405) // 2
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.rectangle([x0 - 10, 0, x0 + 415, 720], fill=(0, 0, 0, 150))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), sh).convert("RGB")
    canvas.paste(fg, (x0, 0))

    d = ImageDraw.Draw(canvas)
    f_brand = _font(FONT_BLACK, 46)
    d.rectangle([28, 26, 36, 84], fill=AMBER)
    d.text((48, 22), (brand or BRAND_NAME).upper(), font=f_brand, fill=WHITE)
    f_sub = _font(FONT_BOLD, 17)
    tag = (tagline or TAGLINE).upper()
    tx = 50
    ty = 80
    for ch in tag:
        d.text((tx, ty), ch, font=f_sub, fill=AMBER)
        tx += d.textlength(ch, font=f_sub) + 2.2
    d.rectangle([50, 106, 50 + 118, 110], fill=RED)
    out_thumb.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_thumb, quality=90, optimize=True, subsampling=1)
    return out_thumb


def make_preview_sheet(video_path, out_path, duration, cols=3, rows=2):
    n = cols * rows
    W, H = 270, 480
    sheet = Image.new("RGB", (cols * W, rows * H), (10, 10, 14))
    with tempfile.TemporaryDirectory() as td:
        for i in range(n):
            t = max(0.0, min(duration - 0.2, duration * (i + 0.5) / n))
            fp = Path(td) / f"p{i}.jpg"
            _run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(video_path),
                  "-frames:v", "1", "-vf", f"scale={W}:{H}", "-q:v", "3", str(fp)], timeout=120)
            if fp.exists():
                im = Image.open(fp).convert("RGB")
                sheet.paste(im, ((i % cols) * W, (i // cols) * H))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=82, optimize=True)
    return out_path
