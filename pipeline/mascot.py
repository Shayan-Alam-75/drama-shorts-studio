"""Original, copyright-free mascot Shorts ("Mithu" halal reminders).

Builds a 1080x1920 30 fps Short from scratch:
- mascot badge (assets/mascot/mithu.jpg) with a gentle bob
- warm emerald background with brand header and handle
- sequential text cards timed to an Urdu voiceover (edge-tts, fallback gTTS)
- no music, no third-party footage -> no Content ID match
"""
from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .common import ROOT, log
from .render_short import FFMPEG, FFPROBE, _run, audio_mean_volume, make_thumbnail, probe

W, H, FPS = 1080, 1920, 30
MASCOT_IMG = ROOT / "assets" / "mascot" / "mithu.jpg"
FONT_DIR = ROOT / "assets" / "fonts"

CREAM = (255, 248, 232)
CREAM_CARD = (255, 249, 236)
DARK_GREEN = (19, 55, 43)
MID_GREEN = (24, 92, 71)
AMBER = (255, 194, 74)
WHITE = (255, 255, 255)
HANDLE = "@dramaedits0-l7l"


def _font(name, size):
    cands = [
        FONT_DIR / name,
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        FONT_DIR / "Poppins-Black.ttf",
    ]
    for p in cands:
        try:
            return ImageFont.truetype(str(p), size)
        except Exception:  # noqa: BLE001
            continue
    return ImageFont.load_default()


def _black(size):
    return _font("Poppins-Black.ttf", size)


def _bold(size):
    return _font("Poppins-Bold.ttf", size)


def _semi(size):
    return _font("Poppins-SemiBold.ttf", size)


def _med(size):
    return _font("Poppins-Medium.ttf", size)


def _gradient(top, mid, bottom):
    """Vertical 3-stop gradient as an RGB image."""
    import numpy as np

    stops = [top, mid, bottom]
    rows = np.zeros((H, 3), dtype=np.float32)
    for y in range(H):
        t = y / (H - 1)
        if t < 0.5:
            k = t / 0.5
            a, b = stops[0], stops[1]
        else:
            k = (t - 0.5) / 0.5
            a, b = stops[1], stops[2]
        rows[y] = [a[c] + (b[c] - a[c]) * k for c in range(3)]
    arr = np.repeat(rows[:, None, :], W, axis=1)
    return Image.fromarray(arr.astype("uint8"), "RGB")


def _glow(size, center, radius, color, strength=1.0):
    import numpy as np

    w, h = size
    y, x = np.ogrid[:h, :w]
    cx, cy = center
    d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / max(1.0, radius)
    alpha = (np.clip(1.0 - d, 0.0, 1.0) ** 2.0) * strength
    layer = np.zeros((h, w, 4), dtype=np.uint8)
    layer[..., 0] = color[0]
    layer[..., 1] = color[1]
    layer[..., 2] = color[2]
    layer[..., 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(layer, "RGBA")


def _star_lattice(base):
    """Subtle 8-point star lattice overlay."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    step = 180
    r = 26
    col = (255, 255, 255, 12)
    for gy in range(-1, H // step + 2):
        for gx in range(-1, W // step + 2):
            cx = gx * step + (step // 2 if gy % 2 else 0)
            cy = gy * step
            pts = []
            for i in range(16):
                ang = math.pi * 2 * i / 16
                rad = r if i % 2 == 0 else r * 0.42
                pts.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
            d.polygon(pts, outline=col)
    return Image.alpha_composite(base.convert("RGBA"), layer)


def make_badge(size=440):
    """Circular mascot sticker with cream ring and amber edge."""
    raw = Image.open(MASCOT_IMG).convert("RGB")
    s = min(raw.size)
    left = (raw.width - s) // 2
    top = (raw.height - s) // 2
    sq = raw.crop((left, top, left + s, top + s)).resize((size, size), Image.Resampling.LANCZOS)

    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size * 4 - 1, size * 4 - 1], fill=255)
    mask = mask.resize((size, size), Image.Resampling.LANCZOS)

    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(sq, (0, 0), mask)

    ring = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    rd.ellipse([0, 0, size - 1, size - 1], outline=AMBER + (255,), width=22)
    rd.ellipse([22, 22, size - 23, size - 23], outline=CREAM + (255,), width=16)
    return Image.alpha_composite(out, ring)


def make_background(item, brand, tagline):
    bg = _gradient((8, 48, 39), (15, 90, 70), (6, 36, 30))
    bg = Image.alpha_composite(bg.convert("RGBA"), _glow((W, H), (540, 430), 560, (255, 196, 80), 0.20))
    bg = Image.alpha_composite(bg, _glow((W, H), (540, 1780), 520, (52, 168, 128), 0.22))
    bg = _star_lattice(bg)
    d = ImageDraw.Draw(bg)

    # Brand header
    d.text((64, 44), (brand or "MITHU").upper(), font=_black(66), fill=WHITE)
    d.text((66, 126), (tagline or "DAILY SUNNAH REMINDERS").upper(), font=_semi(22), fill=AMBER)
    d.rectangle([66, 162, 66 + 96, 167], fill=AMBER)

    # Badge pill (top right)
    badge_text = str(item.get("badge") or "SUNNAH").upper()[:18]
    f_pill = _bold(26)
    tw = int(d.textlength(badge_text, font=f_pill))
    pw = tw + 52
    px1 = W - 58
    px0 = px1 - pw
    d.rounded_rectangle([px0, 62, px1, 62 + 54], radius=27, fill=AMBER)
    d.text((px0 + 26, 62 + 10), badge_text, font=f_pill, fill=DARK_GREEN)

    # Bottom handle (kept above the Shorts UI caption area)
    f_h = _semi(30)
    hw = d.textlength(HANDLE, font=f_h)
    d.text(((W - hw) / 2, 1712), HANDLE, font=f_h, fill=(255, 248, 232, 235))
    foot = "FOLLOW FOR ONE SUNNAH EVERY DAY"
    ff = _semi(22)
    fw = d.textlength(foot, font=ff)
    d.text(((W - fw) / 2, 1762), foot, font=ff, fill=AMBER)
    return bg.convert("RGB")


def _wrap(draw, text, font, max_w):
    out = []
    for raw_line in str(text).split("\n"):
        words = raw_line.split()
        if not words:
            out.append("")
            continue
        line = words[0]
        for word in words[1:]:
            trial = line + " " + word
            if draw.textlength(trial, font=font) <= max_w:
                line = trial
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def make_card_png(text, source, out_path, index=0):
    """Render one full-frame transparent overlay with a centered card."""
    pad_x = 52
    card_x0, card_x1 = 72, W - 136
    max_text_w = (card_x1 - card_x0) - 2 * pad_x
    zone_top, zone_bottom = 690, 1660

    probe_draw = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    for fsize in (68, 64, 60, 56, 52, 48, 44):
        font = _bold(fsize)
        lines = _wrap(probe_draw, text, font, max_text_w)
        line_h = int(fsize * 1.28)
        src_font = _semi(max(26, int(fsize * 0.46)))
        src_lines = _wrap(probe_draw, source, src_font, max_text_w) if source else []
        src_h = (len(src_lines) * int(src_font.size * 1.3) + 36) if src_lines else 0
        content_h = len(lines) * line_h + src_h
        card_h = content_h + 2 * pad_x
        if card_h <= (zone_bottom - zone_top):
            break

    cy0 = zone_top + ((zone_bottom - zone_top) - card_h) // 2
    cy1 = cy0 + card_h

    frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    # Soft shadow
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([card_x0 + 6, cy0 + 14, card_x1 + 6, cy1 + 14],
                                         radius=48, fill=(0, 0, 0, 110))
    sh = sh.filter(ImageFilter.GaussianBlur(22))
    frame = Image.alpha_composite(frame, sh)

    d = ImageDraw.Draw(frame)
    d.rounded_rectangle([card_x0, cy0, card_x1, cy1], radius=48, fill=CREAM_CARD + (250,),
                        outline=AMBER + (255,), width=5)
    # small amber corner tab
    d.rounded_rectangle([card_x0 + 46, cy0 + 34, card_x0 + 46 + 74, cy0 + 34 + 10], radius=5, fill=AMBER)

    y = cy0 + pad_x - 8
    for line in lines:
        if line:
            tw = d.textlength(line, font=font)
            d.text(((W - tw) / 2, y), line, font=font, fill=DARK_GREEN)
        y += line_h

    if src_lines:
        y += 6
        d.line([card_x0 + 90, y, card_x1 - 90, y], fill=(255, 194, 74, 255), width=3)
        y += 18
        for line in src_lines:
            if line:
                tw = d.textlength(line, font=src_font)
                d.text(((W - tw) / 2, y), line, font=src_font, fill=MID_GREEN)
            y += int(src_font.size * 1.3)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    frame.save(out_path)
    return out_path


def _tts_edge(text, out_mp3, voice, rate="+3%"):
    import asyncio
    import edge_tts

    async def go():
        comm = edge_tts.Communicate(text, voice, rate=rate)
        await comm.save(str(out_mp3))

    asyncio.run(go())
    if not out_mp3.exists() or out_mp3.stat().st_size < 800:
        raise RuntimeError("edge-tts produced an empty file")


def _tts_gtts(text, out_mp3):
    from gtts import gTTS

    gTTS(text=text, lang="ur", slow=False).save(str(out_mp3))
    if not out_mp3.exists() or out_mp3.stat().st_size < 800:
        raise RuntimeError("gTTS produced an empty file")


def tts_segment(text, out_mp3, voice="ur-PK-UzmaNeural"):
    errors = []
    for name, fn in (("edge-tts", lambda: _tts_edge(text, out_mp3, voice)),
                     ("gtts", lambda: _tts_gtts(text, out_mp3))):
        try:
            fn()
            log(f"[mascot] tts ok via {name} ({out_mp3.stat().st_size // 1024}KB)")
            return out_mp3
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {type(e).__name__}: {str(e)[:160]}")
            log(f"[mascot] tts {name} failed: {str(e)[:160]}")
    raise RuntimeError("All TTS engines failed: " + " | ".join(errors))


def _probe_duration(path):
    p = _run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
              "-of", "default=nw=1:nk=1", str(path)], timeout=60)
    return float((p.stdout or "0").strip() or 0)


def _silence_wav(path, seconds):
    _run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
          "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", f"{seconds:.3f}",
          "-c:a", "pcm_s16le", str(path)], timeout=120)
    return path


def _to_wav(src, dst):
    _run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
          "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(dst)], timeout=120)
    return dst


def build_voice_and_timing(segments, workdir):
    """TTS each segment, build the timeline and a single loudness-normalized voice track."""
    workdir = Path(workdir)
    lead, gap, tail = 0.45, 0.35, 0.8
    parts = []
    starts = []
    durations = []
    t = lead
    if lead > 0:
        parts.append(_silence_wav(workdir / "sil_lead.wav", lead))
    for i, seg in enumerate(segments):
        voice_text = str(seg.get("voice") or "").strip()
        if not voice_text:
            raise RuntimeError(f"segment {i} has no voice text")
        mp3 = workdir / f"seg{i}.mp3"
        tts_segment(voice_text, mp3, voice=str(seg.get("voice_name") or "ur-PK-UzmaNeural"))
        wav = _to_wav(mp3, workdir / f"seg{i}.wav")
        dur = _probe_duration(wav)
        if dur < 0.5:
            raise RuntimeError(f"segment {i} audio too short ({dur:.2f}s)")
        starts.append(t)
        durations.append(dur)
        parts.append(wav)
        t += dur
        if i < len(segments) - 1:
            parts.append(_silence_wav(workdir / f"sil_gap{i}.wav", gap))
            t += gap
    if tail > 0:
        parts.append(_silence_wav(workdir / "sil_tail.wav", tail))
        t += tail

    list_file = workdir / "concat.txt"
    with open(list_file, "w", encoding="utf-8") as fh:
        for p in parts:
            fh.write(f"file '{Path(p).resolve().as_posix()}'\n")
    voice = workdir / "voice.wav"
    _run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
          "-i", str(list_file), "-filter:a", "loudnorm=I=-14:TP=-1.5:LRA=11",
          "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(voice)], timeout=300)
    total = t
    return voice, starts, durations, total, gap


def render_mascot_short(item, out_video, out_thumb, style=None, brand="Mithu",
                        tagline="DAILY SUNNAH REMINDERS"):
    out_video = Path(out_video)
    out_thumb = Path(out_thumb)
    out_video.parent.mkdir(parents=True, exist_ok=True)
    out_thumb.parent.mkdir(parents=True, exist_ok=True)

    segments = item.get("segments") or []
    if not isinstance(segments, list) or len(segments) < 2:
        raise RuntimeError("mascot item needs at least 2 segments")
    if not MASCOT_IMG.exists():
        raise RuntimeError(f"mascot image missing: {MASCOT_IMG}")

    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        bg_path = td / "bg.png"
        make_background(item, brand, tagline).save(bg_path)
        badge_path = td / "badge.png"
        make_badge(440).save(badge_path)

        voice, starts, durs, total, gap = build_voice_and_timing(segments, td)
        if total > 58.0:
            raise RuntimeError(f"mascot short too long: {total:.1f}s > 58s")

        card_paths = []
        for i, seg in enumerate(segments):
            cp = td / f"card{i}.png"
            make_card_png(str(seg.get("screen") or ""), str(seg.get("source") or ""), cp, index=i)
            card_paths.append(cp)

        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error"]
        for p in [bg_path, badge_path] + card_paths:
            cmd += ["-loop", "1", "-framerate", str(FPS), "-t", f"{total:.3f}", "-i", str(p)]
        cmd += ["-i", str(voice)]
        audio_idx = 2 + len(card_paths)

        graph = [
            f"[0:v]format=rgba[bgv]",
            f"[1:v]format=rgba[bdg]",
            f"[bgv][bdg]overlay=x=(main_w-overlay_w)/2:y='196+12*sin(2*PI*t/3)':format=auto[v0]",
        ]
        prev = "v0"
        for i in range(len(card_paths)):
            s = max(0.0, starts[i] - 0.12)
            e = min(total, starts[i] + durs[i] + (gap * 0.9 if i < len(segments) - 1 else 0.5))
            nxt = f"v{i + 1}"
            graph.append(f"[{prev}][{2 + i}:v]overlay=x=0:y=0:format=auto:enable='between(t,{s:.3f},{e:.3f})'[{nxt}]")
            prev = nxt
        graph.append(f"[{prev}]format=yuv420p[vout]")
        fc = ";".join(graph)

        cmd += ["-filter_complex", fc, "-map", "[vout]", "-map", f"{audio_idx}:a",
                "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
                "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p", "-r", str(FPS),
                "-g", str(FPS * 2), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-movflags", "+faststart", str(out_video)]
        _run(cmd, timeout=1800)

    op = probe(out_video)
    mean_db = audio_mean_volume(out_video)
    problems = []
    if op["width"] != W or op["height"] != H:
        problems.append(f"dimensions {op['width']}x{op['height']} != {W}x{H}")
    if abs((op["fps"] or 0) - FPS) > 0.2:
        problems.append(f"fps {op['fps']} != {FPS}")
    if op["vcodec"] != "h264":
        problems.append(f"vcodec {op['vcodec']} != h264")
    if not op["has_audio"]:
        problems.append("no audio stream")
    if abs((op["duration"] or 0) - total) > 1.5:
        problems.append(f"duration {op['duration']} != {total:.2f}")
    if (op["duration"] or 0) > 59.5:
        problems.append("duration over safe 60s limit")
    if mean_db is not None and mean_db < -45.0:
        problems.append(f"audio too quiet or silent (mean {mean_db} dB)")
    if problems:
        raise RuntimeError("Mascot short failed validation: " + "; ".join(problems))

    try:
        make_thumbnail(out_video, out_thumb, brand, tagline,
                       t=min(max(0.6, total * 0.25), max(0.1, total - 0.6)))
    except Exception as e:  # noqa: BLE001
        log("[mascot] thumbnail render failed:", str(e)[:200])

    return {
        "video": op,
        "source": {"kind": "generated", "mascot": "mithu", "width": W, "height": H,
                   "fps": FPS, "duration": round(total, 2)},
        "clip_start": 0.0,
        "clip_duration": round(float(op["duration"]), 2),
        "audio_mean_db": mean_db,
        "validation": "ok",
        "max_duration_cap": 58.0,
        "mascot": "Mithu",
        "segments": len(segments),
        "voice": "ur-PK-UzmaNeural (edge-tts, fallback gTTS)",
        "music": "none",
    }


def make_avatar(out_path="branding/avatar.png", size=1024):
    """Channel avatar: mascot sticker on emerald gradient with brand name."""
    canvas = _gradient((8, 48, 39), (15, 90, 70), (6, 36, 30)).resize((size, size), Image.Resampling.LANCZOS)
    canvas = Image.alpha_composite(canvas.convert("RGBA"), _glow((size, size), (size / 2, size * 0.52),
                                                                 size * 0.62, (255, 196, 80), 0.22))
    badge = make_badge(int(size * 0.60))
    x = (size - badge.width) // 2
    y = int(size * 0.07)
    canvas.alpha_composite(badge, (x, y))
    d = ImageDraw.Draw(canvas)
    txt = "MITHU"
    f = _black(int(size * 0.13))
    tw = d.textlength(txt, font=f)
    d.text(((size - tw) / 2, int(size * 0.715)), txt, font=f, fill=WHITE)
    sub = "DAILY SUNNAH REMINDERS"
    fs = _semi(int(size * 0.036))
    sw = d.textlength(sub, font=fs)
    d.text(((size - sw) / 2, int(size * 0.872)), sub, font=fs, fill=AMBER)
    out = ROOT / out_path
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out, quality=95)
    return out


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "--avatar":
        p = make_avatar()
        print("avatar:", p)
