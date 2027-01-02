#!/usr/bin/env python3
"""Create incoming/ and outputs/ in the shared YT Drive folder and rewrite config.py."""
from __future__ import annotations

import argparse
import re
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.common import ROOT, STATE_DIR, log, utc_now, write_json  # noqa: E402
from pipeline.drive import build_drive, ensure_folder, list_folder  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parent", default="11HbBckyD5wLFKKNcRW1QkGzuXV2oT6ku")
    args = ap.parse_args()
    status = {"at": utc_now(), "parent": args.parent, "ok": False,
              "folders": {}, "counts": {}, "error": ""}
    try:
        drive = build_drive()
        log("[bootstrap] drive ready")
        for name in ("incoming", "outputs"):
            fid = ensure_folder(drive, args.parent, name)
            status["folders"][name] = fid
            files = list_folder(drive, fid)
            status["counts"][name] = len(files)
            log(f"[bootstrap] {name}: {fid} ({len(files)} item(s))")
        cfg = ROOT / "pipeline" / "config.py"
        text = cfg.read_text(encoding="utf-8")
        text = re.sub(r'DRIVE_ROOT_FOLDER_ID\s*=\s*"[^"]*"',
                      f'DRIVE_ROOT_FOLDER_ID = "{args.parent}"', text)
        text = re.sub(r'DRIVE_INCOMING_FOLDER_ID\s*=\s*"[^"]*"',
                      f'DRIVE_INCOMING_FOLDER_ID = "{status["folders"]["incoming"]}"', text)
        text = re.sub(r'DRIVE_RENDERED_FOLDER_ID\s*=\s*"[^"]*"',
                      f'DRIVE_RENDERED_FOLDER_ID = "{status["folders"]["outputs"]}"', text)
        cfg.write_text(text, encoding="utf-8")
        status["ok"] = True
        log("[bootstrap] config.py updated")
    except Exception as e:  # noqa: BLE001
        status["error"] = f"{type(e).__name__}: {e}"[:800]
        log("[bootstrap] ERROR:", status["error"])
        traceback.print_exc()
    finally:
        write_json(STATE_DIR / "bootstrap.json", status)
    if not status["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
