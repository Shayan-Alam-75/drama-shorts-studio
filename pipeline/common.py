"""Shared helpers for the Drama Shorts Studio pipeline."""
from __future__ import annotations

import base64
import datetime as _dt
import json
import os
import sys
import urllib.parse
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "state"
PROCESSED_FILE = STATE_DIR / "processed.json"
QUOTA_FILE = STATE_DIR / "quota.json"
FAILED_FILE = STATE_DIR / "failed.json"
SOURCES_FILE = ROOT / "pipeline" / "sources.json"
STYLE_FILE = ROOT / "pipeline" / "style.json"
BRANDING_DIR = ROOT / "branding"
ASSETS_DIR = ROOT / "assets"


def log(*a):
    print(*a, flush=True)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def _decode_b64(raw):
    s = "".join(raw.split())
    s = s.replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    return base64.b64decode(s)


def decode_env_json(name, required=False):
    """Read a JSON secret from an env var. Accepts raw JSON or base64 JSON (any padding)."""
    raw = os.environ.get(name, "").strip().lstrip("\ufeff")
    if not raw:
        if required:
            raise RuntimeError(f"Missing env secret: {name}")
        return None
    if raw.startswith("{"):
        return json.loads(raw)
    candidates = [raw]
    if raw[:8].upper().startswith("%7B") or raw[:3] in ("%7B", "%7b"):
        candidates.insert(0, urllib.parse.unquote(raw))
    last = None
    for cand in candidates:
        for _attempt in range(2):
            try:
                data = _decode_b64(cand)
            except Exception as e:  # noqa: BLE001
                last = e
                break
            text = None
            try:
                text = data.decode("utf-8-sig").strip()
            except UnicodeDecodeError as e:
                last = e
                try:
                    t16 = data.decode("utf-16").strip()
                    if t16.startswith("{"):
                        return json.loads(t16)
                except Exception:  # noqa: BLE001
                    pass
                break
            if text.startswith("{"):
                return json.loads(text)
            last = ValueError("decoded value is not a JSON object")
            cand = text  # allow double base64
    raise RuntimeError(
        f"Secret {name} is not valid base64 JSON: {last}; len={len(raw)} head={raw[:3]!r}"
    )


def quota_day():
    """YouTube quota resets at midnight Pacific Time."""
    return _dt.datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")


def utc_now():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(cmd, cwd=None, timeout=1800, check=True, capture=True, env=None):
    import subprocess
    p = subprocess.run(cmd, cwd=cwd, timeout=timeout, env=env,
                       capture_output=capture, text=True, encoding="utf-8", errors="replace")
    if check and p.returncode != 0:
        tail = ((p.stderr or "") + "\n" + (p.stdout or ""))[-2500:]
        raise RuntimeError(f"Command failed ({p.returncode}): {' '.join(map(str, cmd[:8]))}\n{tail}")
    return p
