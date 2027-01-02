#!/usr/bin/env python3
"""Admin actions: delete a video and/or reset a processed source key."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.common import PROCESSED_FILE, log, read_json, utc_now, write_json  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--delete-video", default="")
    ap.add_argument("--reset-key", default="")
    ap.add_argument("--reason", default="")
    args = ap.parse_args()
    if not args.delete_video and not args.reset_key:
        raise SystemExit("nothing to do")
    out = {"at": utc_now(), "reason": args.reason, "deleted_video_id": None,
           "deleted": False, "reset_key": None, "reset": False}
    if args.delete_video:
        from pipeline.yt import build_client
        yt = build_client()
        yt.videos().delete(id=args.delete_video).execute()
        out["deleted"] = True
        out["deleted_video_id"] = args.delete_video
        log("deleted video", args.delete_video)
    if args.reset_key:
        proc = read_json(PROCESSED_FILE, {"version": 1, "items": {}}) or {}
        items = proc.get("items") or {}
        if args.reset_key in items:
            out["reset_key"] = args.reset_key
            out["previous"] = items.pop(args.reset_key)
            out["reset"] = True
            proc["items"] = items
            write_json(PROCESSED_FILE, proc)
            log("reset key", args.reset_key)
        else:
            log("key not found:", args.reset_key)
    st_dir = Path(PROCESSED_FILE).parent
    admin_log = read_json(st_dir / "admin_log.json", {"items": []}) or {"items": []}
    admin_log.setdefault("items", []).append(out)
    write_json(st_dir / "admin_log.json", admin_log)
    print("ADMIN_DONE deleted=%s reset=%s" % (out["deleted"], out["reset"]), flush=True)


if __name__ == "__main__":
    main()
