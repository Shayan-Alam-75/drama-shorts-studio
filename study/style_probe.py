#!/usr/bin/env python3
"""Probe: exact upload times, black bars, edge density, persistent overlays."""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from study import analyze_channel as ac  # noqa: E402

OUT = Path("study/report/style_probe.json")
WORK = Path("study_work_probe")
IDS = ["cnv8IvUlzvg", "CEvBfatSNQ4", "amKpVTbobyM", "Zmkv67hQd24", "dT3AacC2g4I", "KyN8YwczeGA", "5PBNWklrJlQ"]


def _bars(lum):
    n, h, w = lum.shape
    row = lum.mean(axis=(0, 2))
    top = 0
    for y in range(h):
        if row[y] < 0.045:
            top += 1
        else:
            break
    bot = 0
    for y in range(h - 1, -1, -1):
        if row[y] < 0.045:
            bot += 1
        else:
            break
    return round(top / h, 3), round(bot / h, 3)


def probe_one(vid, listing_item):
    meta = ac.get_video_metadata(vid, listing_item)
    pr, err = ac.fetch_player(vid, retries=2)
    if not pr:
        return {"id": vid, "error": err}
    sb, err = ac.fetch_storyboard_frames(pr, vid, WORK)
    if err:
        return {"id": vid, "error": err}
    frames = sb["frames"]
    lv = sb["level"]
    w, h = lv["width"], lv["height"]
    arr = np.stack([np.asarray(Image.open(f).convert("RGB").resize((w, h)), dtype=np.float32) / 255.0 for f in frames])
    n = len(arr)
    lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    top_bar, bot_bar = _bars(lum)
    gx = np.abs(np.diff(lum, axis=2, prepend=lum[:, :, :1]))
    gy = np.abs(np.diff(lum, axis=1, prepend=lum[:, :1, :]))
    g = np.sqrt(gx * gx + gy * gy)
    strong = g > 0.20
    persist = strong.mean(axis=0) > 0.55
    regions = {"top": slice(0, int(h * 0.16)), "mid": slice(int(h * 0.16), int(h * 0.72)),
               "bottom": slice(int(h * 0.72), h)}
    density = {k: round(float(strong[:, s, :].mean()), 4) for k, s in regions.items()}
    pers = {k: round(float(persist[s, :].mean()), 4) for k, s in regions.items()}
    med = np.median(arr, axis=0)
    med_lum = 0.299 * med[..., 0] + 0.587 * med[..., 1] + 0.114 * med[..., 2]
    mf = (pr.get("microformat") or {}).get("playerMicroformatRenderer") or {}
    return {
        "id": vid, "title": meta.get("title"), "duration": meta.get("duration"),
        "upload_date": meta.get("upload_date"),
        "publish_date": mf.get("publishDate") or mf.get("uploadDate"),
        "top_black_bar_frac": top_bar, "bottom_black_bar_frac": bot_bar,
        "edge_density": density, "persistent_edge_frac": pers,
        "median_luma": round(float(np.mean(med_lum)), 3),
        "mean_saturation": round(float(np.mean((arr.max(axis=3) - arr.min(axis=3)) / (arr.max(axis=3) + 1e-5))), 3),
        "frames": n, "tile": f"{w}x{h}",
    }


def main():
    listing = ac.fetch_channel_listing()
    by_id = {x["id"]: x for x in listing}
    rows = []
    for vid in IDS:
        item = by_id.get(vid, {"id": vid, "title": ""})
        try:
            row = probe_one(vid, item)
        except Exception as e:  # noqa: BLE001
            row = {"id": vid, "error": f"{type(e).__name__}: {e}"}
        rows.append(row)
        print("PROBE " + json.dumps(row, ensure_ascii=False), flush=True)
    dated = []
    for r in rows:
        p = r.get("publish_date") or ""
        if p:
            try:
                dated.append((datetime.fromisoformat(p.replace("Z", "+00:00")), r))
            except Exception:  # noqa: BLE001
                pass
    dated.sort(key=lambda x: x[0])
    gaps = [round((b[0] - a[0]).total_seconds() / 3600.0, 1) for a, b in zip(dated, dated[1:])]
    out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rows": rows,
        "cadence": {
            "publish_dates_utc": [dt.strftime("%Y-%m-%dT%H:%M:%SZ") for dt, _ in dated],
            "gap_hours": gaps,
            "upload_hour_utc": [round(dt.hour + dt.minute / 60.0, 2) for dt, _ in dated],
            "upload_hour_pkt": [round((dt + timedelta(hours=5)).hour + (dt + timedelta(hours=5)).minute / 60.0, 2) for dt, _ in dated],
            "median_gap_hours": (sorted(gaps)[len(gaps) // 2] if gaps else None),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("PROBE_DONE", OUT, flush=True)


if __name__ == "__main__":
    main()
