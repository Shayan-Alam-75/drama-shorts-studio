#!/usr/bin/env python3
"""Generate channel branding (banner, watermark, avatar) and apply banner + watermark via API.

Avatar/profile picture cannot be set through the YouTube Data API. The script saves
branding/avatar.png and prints its paths so the user can upload it once in Studio.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.common import BRANDING_DIR, ROOT, log, read_json, utc_now, write_json  # noqa: E402

FONT_BLACK = ROOT / "assets" / "fonts" / "Poppins-Black.ttf"
FONT_BOLD_CANDS = [
    ROOT / "assets" / "fonts" / "Poppins-Bold.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    FONT_BLACK,
]
FONT_BOLD = next((p for p in FONT_BOLD_CANDS if Path(p).exists()), FONT_BLACK)
FONT_REG_CANDS = [
    ROOT / "assets" / "fonts" / "Poppins-Medium.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    FONT_BOLD,
]
FONT_REG = next((p for p in FONT_REG_CANDS if Path(p).exists()), FONT_BOLD)

WHITE = (255, 255, 255, 255)
AMBER = (255, 190, 30, 255)
AMBER_SOFT = (255, 214, 100, 255)
RED = (255, 48, 72, 255)
DARK = (8, 10, 18)
MUTED = (176, 182, 196, 255)


def _font(path, size):
    return ImageFont.truetype(str(path), size)


def _radial_glow(size, center, radius, color, strength=1.0):
    w, h = size
    y, x = np.ogrid[:h, :w]
    cx, cy = center
    d = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / max(1.0, radius)
    alpha = np.clip(1.0 - d, 0.0, 1.0) ** 2.2 * strength
    layer = np.zeros((h, w, 4), dtype=np.uint8)
    layer[..., 0] = color[0]
    layer[..., 1] = color[1]
    layer[..., 2] = color[2]
    layer[..., 3] = (alpha * 255).astype(np.uint8)
    return Image.fromarray(layer, "RGBA")


def _text_w(draw, text, font, spacing=0):
    if not text:
        return 0
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0] + spacing * max(0, len(text) - 1)


def _draw_spaced(draw, xy, text, font, fill, spacing=0, anchor="la"):
    """Draw text with extra letter spacing. anchor la/ma only."""
    x, y = xy
    total = _text_w(draw, text, font, spacing)
    if anchor == "ma":
        x -= total / 2
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        bbox = draw.textbbox((0, 0), ch, font=font)
        x += (bbox[2] - bbox[0]) + spacing
    return total


def _pulse_points(x0, y0, width, amp):
    """ECG-like pulse line points."""
    seg = width / 14.0
    return [
        (x0, y0), (x0 + seg * 3, y0), (x0 + seg * 4.2, y0 + amp * 0.45),
        (x0 + seg * 5.2, y0 - amp), (x0 + seg * 6.4, y0 + amp * 0.85),
        (x0 + seg * 7.4, y0 - amp * 0.2), (x0 + seg * 9, y0),
        (x0 + width, y0),
    ]


def draw_emblem(size, transparent=False):
    """Square emblem: play triangle + pulse line in rounded tile."""
    S = size
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0 if transparent else 255))
    d = ImageDraw.Draw(img)
    rad = int(S * 0.24)
    # tile
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=rad, fill=(12, 15, 26, 255) if not transparent else (12, 15, 26, 235))
    # gradient border: draw two arcs of color
    bw = max(4, S // 34)
    d.rounded_rectangle([bw // 2, bw // 2, S - 1 - bw // 2, S - 1 - bw // 2], radius=rad - bw // 2,
                        outline=(255, 190, 30, 255), width=bw)
    # red corner accent
    d.arc([bw // 2, bw // 2, S - 1 - bw // 2, S - 1 - bw // 2], start=200, end=330, fill=(255, 48, 72, 255), width=bw)
    # play triangle (cut-out style)
    cx, cy = S * 0.5, S * 0.48
    t = S * 0.23
    tri = [(cx - t * 0.72, cy - t), (cx - t * 0.72, cy + t), (cx + t * 1.05, cy)]
    d.polygon(tri, fill=(255, 255, 255, 255))
    # pulse line across lower area
    pts = _pulse_points(S * 0.17, S * 0.79, S * 0.66, S * 0.075)
    d.line(pts, fill=(255, 190, 30, 255), width=max(4, S // 48), joint="curve")
    return img


def make_banner(brand="Drama Pulse", tagline="DAILY DRAMA SHORTS", out_path=None):
    W, H = 2560, 1440
    out_path = Path(out_path or (BRANDING_DIR / "banner.jpg"))
    # background gradient
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    base = np.zeros((H, W, 3), dtype=np.float32)
    base[..., 0] = 8 + 12 * (x / W) + 18 * (y / H)
    base[..., 1] = 9 + 8 * (x / W) + 9 * (y / H)
    base[..., 2] = 18 + 20 * (1 - x / W) + 12 * (1 - y / H)
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    # decorative glows (outside safe area mostly)
    img.alpha_composite(_radial_glow((W, H), (W * 0.28, H * 0.48), W * 0.32, (255, 140, 0), 0.55))
    img.alpha_composite(_radial_glow((W, H), (W * 0.74, H * 0.56), W * 0.30, (255, 40, 80), 0.35))
    img.alpha_composite(_radial_glow((W, H), (W * 0.5, H * 0.5), W * 0.42, (30, 60, 140), 0.32))
    d = ImageDraw.Draw(img)
    # film strip top/bottom + diagonal streak accents
    for yy, hh, alpha in ((0, 54, 255), (H - 54, 54, 255)):
        strip = Image.new("RGBA", (W, hh), (0, 0, 0, 235))
        sd = ImageDraw.Draw(strip)
        for sx in range(-40, W, 120):
            sd.rounded_rectangle([sx, 14, sx + 68, hh - 14], radius=10, fill=(26, 28, 38, 255))
        img.alpha_composite(strip, (0, yy))
    # speed lines
    for k in range(5):
        xx = W * (0.06 + 0.045 * k)
        d.line([(xx, H * 0.15), (xx + W * 0.10, H * 0.30)], fill=(255, 190, 30, 28 + 10 * k), width=3)
    # subtle grid dots
    for gx in range(80, W, 96):
        for gy in range(96, H, 96):
            if (gx // 96 + gy // 96) % 2 == 0:
                d.ellipse([gx, gy, gx + 3, gy + 3], fill=(255, 255, 255, 16))
    # giant translucent DP watermark far right
    try:
        big = _font(FONT_BLACK, 760)
        d.text((W * 0.80, H * 0.50), "DP", font=big, fill=(255, 255, 255, 14), anchor="mm")
    except Exception:  # noqa: BLE001
        pass

    # SAFE AREA 1235 x 338 centered
    sx0, sy0, sw, sh = (W - 1235) // 2, (H - 338) // 2, 1235, 338
    # soft glass panel inside safe area
    panel = Image.new("RGBA", (sw, sh + 26), (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    pd.rounded_rectangle([0, 0, sw - 1, sh + 25], radius=40, fill=(5, 7, 14, 120), outline=(255, 190, 30, 58), width=2)
    img.alpha_composite(panel, (sx0, sy0 - 13))

    # emblem on the left inside safe area
    em_size = 210
    emblem = draw_emblem(em_size)
    safe = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    sd = ImageDraw.Draw(safe)
    em_x = 36
    em_y = (sh - em_size) // 2 - 6
    safe.alpha_composite(emblem, (em_x, em_y))

    words = brand.upper().split()
    if len(words) >= 2:
        parts = [(" ".join(words[:-1]), WHITE), (words[-1], AMBER)]
    else:
        parts = [(words[0] if words else "DRAMA", AMBER)]

    # choose font size to fit remaining width
    tx = em_x + em_size + 40
    avail = sw - tx - 42
    fs = 138
    while fs > 60:
        f_main = _font(FONT_BLACK, fs)
        total = sum(_text_w(sd, p[0], f_main) for p in parts) + int(fs * 0.34) * (len(parts) - 1)
        if total <= avail:
            break
        fs -= 4
    f_main = _font(FONT_BLACK, fs)
    f_tag = _font(FONT_BOLD, 30)
    spacing_tag = 7
    tag_h = 38
    total_h = fs * 1.12 + 16 + tag_h
    ty = (sh - total_h) / 2
    cx = tx
    for text, col in parts:
        # shadow
        sd.text((cx + 4, ty + 7), text, font=f_main, fill=(0, 0, 0, 170))
        sd.text((cx, ty), text, font=f_main, fill=col)
        cx += _text_w(sd, text, f_main) + int(fs * 0.34)
    # tagline
    tag_y = ty + fs * 1.12 + 8
    _draw_spaced(sd, (tx + 4, tag_y), tagline, f_tag, AMBER_SOFT, spacing=spacing_tag)
    # underline pulse
    pts = _pulse_points(tx + 4, tag_y + 46 + 10, min(avail, 620), 12)
    sd.line(pts, fill=(255, 60, 80, 230), width=4, joint="curve")
    img.alpha_composite(safe, (sx0, sy0 - 6))
    # subtle grain
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 4.0, (H, W, 1)).astype(np.float32)
    arr = np.asarray(img.convert("RGB")).astype(np.float32) + noise
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, quality=93, optimize=True, subsampling=1)
    return out_path


def make_watermark(brand="Drama Pulse", out_path=None):
    """Square transparent watermark, 300x300 (>=150x150, <1MB)."""
    S = 300
    out_path = Path(out_path or (BRANDING_DIR / "watermark.png"))
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # rounded tile
    d.rounded_rectangle([6, 6, S - 7, S - 7], radius=62, fill=(9, 11, 20, 225), outline=(255, 190, 30, 255), width=8)
    d.arc([6, 6, S - 7, S - 7], start=195, end=320, fill=(255, 48, 72, 255), width=8)
    # play + pulse
    cx, cy = S * 0.48, S * 0.44
    t = S * 0.17
    d.polygon([(cx - t * 0.7, cy - t), (cx - t * 0.7, cy + t), (cx + t * 1.0, cy)], fill=(255, 255, 255, 255))
    pts = _pulse_points(S * 0.20, S * 0.78, S * 0.60, S * 0.065)
    d.line(pts, fill=(255, 190, 30, 255), width=9, joint="curve")
    # brand initials tiny at bottom
    f = _font(FONT_BLACK, 28)
    d.text((S / 2, S * 0.905), "DP", font=f, fill=(255, 255, 255, 220), anchor="mm")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def make_avatar(brand="Drama Pulse", out_path=None):
    """1024x1024 profile picture. YouTube displays it as a circle."""
    S = 1024
    out_path = Path(out_path or (BRANDING_DIR / "avatar.png"))
    # background radial gradient
    y, x = np.mgrid[0:S, 0:S].astype(np.float32)
    cx, cy = S / 2, S / 2
    r = np.sqrt((x - cx) ** 2 + (y - cy) ** 2) / (S * 0.62)
    base = np.zeros((S, S, 3), dtype=np.float32)
    base[..., 0] = 26 - 18 * np.clip(r, 0, 1) + 26 * (1 - y / S)
    base[..., 1] = 18 - 10 * np.clip(r, 0, 1) + 12 * (1 - x / S)
    base[..., 2] = 48 - 30 * np.clip(r, 0, 1) + 22 * (y / S)
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    img.alpha_composite(_radial_glow((S, S), (S * 0.5, S * 0.42), S * 0.42, (255, 160, 0), 0.70))
    img.alpha_composite(_radial_glow((S, S), (S * 0.62, S * 0.62), S * 0.38, (255, 40, 80), 0.45))
    d = ImageDraw.Draw(img)
    # rotating rays (subtle)
    for k in range(18):
        a = k * (2 * math.pi / 18)
        x1, y1 = cx + math.cos(a) * S * 0.18, cy + math.sin(a) * S * 0.18
        x2, y2 = cx + math.cos(a) * S * 0.74, cy + math.sin(a) * S * 0.74
        d.line([(x1, y1), (x2, y2)], fill=(255, 255, 255, 9), width=6)
    # outer ring (kept inside circle display)
    d.ellipse([66, 66, S - 66, S - 66], outline=(255, 190, 30, 150), width=8)
    d.arc([66, 66, S - 66, S - 66], start=200, end=330, fill=(255, 48, 72, 220), width=8)
    # big DP monogram
    f_dp = _font(FONT_BLACK, 300)
    d.text((S / 2 + 8, S * 0.45 + 12), "DP", font=f_dp, fill=(0, 0, 0, 170), anchor="mm")
    d.text((S / 2, S * 0.45), "DP", font=f_dp, fill=(255, 255, 255, 255), anchor="mm")
    # accent second letter? keep DP white, add amber pulse underline
    pts = _pulse_points(S * 0.20, S * 0.69, S * 0.60, S * 0.075)
    d.line(pts, fill=(255, 48, 72, 235), width=18, joint="curve")
    d.line(pts, fill=(255, 190, 30, 255), width=9, joint="curve")
    # brand text
    f_brand = _font(FONT_BLACK, 58)
    _draw_spaced(d, (S / 2, S * 0.79), brand.upper(), f_brand, (255, 255, 255, 245), spacing=5, anchor="ma")
    f_tag = _font(FONT_BOLD, 26)
    _draw_spaced(d, (S / 2, S * 0.865), "DRAMA SHORTS", f_tag, AMBER, spacing=7, anchor="ma")
    # vignette (keep circular edge dark)
    vig = Image.new("L", (S, S), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-int(S * 0.08), -int(S * 0.08), int(S * 1.08), int(S * 1.08)], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(18))
    dark = Image.new("RGBA", (S, S), (4, 5, 10, 255))
    img = Image.composite(img, dark, vig)
    # grain
    noise = np.random.default_rng(11).normal(0, 3.0, (S, S, 1)).astype(np.float32)
    arr = np.asarray(img.convert("RGB")).astype(np.float32) + noise
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--brand", default=os.environ.get("CHANNEL_NAME", "Drama Pulse"))
    ap.add_argument("--tagline", default="DAILY DRAMA SHORTS")
    ap.add_argument("--generate-only", action="store_true")
    ap.add_argument("--apply", action="store_true", help="apply banner + watermark to the channel")
    args = ap.parse_args()
    BRANDING_DIR.mkdir(parents=True, exist_ok=True)
    banner = make_banner(args.brand, args.tagline, BRANDING_DIR / "banner.jpg")
    watermark = make_watermark(args.brand, BRANDING_DIR / "watermark.png")
    avatar = make_avatar(args.brand, BRANDING_DIR / "avatar.png")
    meta = {
        "brand": args.brand,
        "tagline": args.tagline,
        "generated_at": utc_now(),
        "files": {
            "banner": {"path": str(banner.relative_to(ROOT)), "size_bytes": banner.stat().st_size, "dimensions": "2560x1440"},
            "watermark": {"path": str(watermark.relative_to(ROOT)), "size_bytes": watermark.stat().st_size, "dimensions": "300x300"},
            "avatar": {"path": str(avatar.relative_to(ROOT)), "size_bytes": avatar.stat().st_size, "dimensions": "1024x1024"},
        },
    }
    write_json(BRANDING_DIR / "meta.json", meta)
    log("generated:", json.dumps(meta["files"], indent=2))

    if args.apply:
        # Set by env or argument from workflow; branding workflow provides YT_OAUTH_JSON
        from pipeline.yt import build_client, get_channel, upload_banner, set_watermark
        youtube = build_client()
        ch = get_channel(youtube)
        cid = ch["id"]
        title = ch.get("snippet", {}).get("title", "")
        desc = ch.get("snippet", {}).get("description", "")
        log("channel:", cid, title)
        url = upload_banner(youtube, banner, cid, title, desc)
        wm = set_watermark(youtube, watermark, cid)
        meta["applied"] = {
            "channel_id": cid,
            "channel_title": title,
            "banner_external_url": url,
            "watermark_response": wm,
            "applied_at": utc_now(),
        }
        write_json(BRANDING_DIR / "meta.json", meta)

    # Mirror branding assets to the shared Drive branding folder for easy access.
    try:
        from pipeline.config import DRIVE_BRANDING_FOLDER_ID
        from pipeline.drive import build_drive, upload_or_replace
        drive = build_drive()
        links = {}
        for key, fname, mime in (
            ("banner", "banner.jpg", "image/jpeg"),
            ("watermark", "watermark.png", "image/png"),
            ("avatar", "avatar.png", "image/png"),
        ):
            resp = upload_or_replace(drive, BRANDING_DIR / fname, DRIVE_BRANDING_FOLDER_ID,
                                     name=fname, mimetype=mime)
            links[key] = resp.get("webViewLink")
        meta["drive"] = links
        write_json(BRANDING_DIR / "meta.json", meta)
        log("DRIVE_LINKS=" + json.dumps(links))
    except Exception as e:  # noqa: BLE001
        body = getattr(e, "content", b"")
        body_txt = body.decode("utf-8", "replace")[:1200] if isinstance(body, (bytes, bytearray)) else str(body)[:1200]
        log("drive upload skipped:", str(e)[:600], body_txt)

    log("AVATAR_PATH=" + str(avatar))
    log("BANNER_PATH=" + str(banner))
    log("WATERMARK_PATH=" + str(watermark))


if __name__ == "__main__":
    main()
