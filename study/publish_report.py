#!/usr/bin/env python3
"""Publish text report artifacts to the repo (study report, summary, listing)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "study" / "results"
REPORT_DEST = ROOT / "study" / "report"
REPORT_DEST.mkdir(parents=True, exist_ok=True)


def publish():
    pairs = [
        (ART / "report.md", "report.md"),
        (ART / "summary.csv", "summary.csv"),
        (ART / "listing.json", "listing.json"),
    ]
    added = False
    for src, name in pairs:
        if src.exists():
            dest = REPORT_DEST / name
            dest.write_bytes(src.read_bytes())
            print(f"[publish] {name}")
            added = True
    if not added:
        print("[publish] no report artifacts found")
    return added


def maybe_commit():
    if not publish():
        return
    subprocess.run(
        ["git", "add", "study/report"],
        cwd=ROOT,
        check=False,
    )
    p = subprocess.run(
        ["git", "diff", "--cached", "--quiet"],
        cwd=ROOT,
        capture_output=True,
    )
    if p.returncode == 0:
        print("[publish] no study report changes")
        return
    subprocess.run(
        ["git", "commit", "-q", "-m", "Update kgf1edit study report [skip ci]"],
        cwd=ROOT,
        check=False,
    )
    subprocess.run(
        ["git", "pull", "--rebase", "--autostash", "origin", "main"],
        cwd=ROOT,
        check=False,
    )
    subprocess.run(
        ["git", "push"],
        cwd=ROOT,
        check=False,
    )
    print("[publish] study report committed and pushed")


if __name__ == "__main__":
    sys.exit(0 if maybe_commit() else 1)
