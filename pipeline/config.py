"""Pipeline configuration constants."""
from __future__ import annotations

import os

BRAND_NAME = os.environ.get("CHANNEL_NAME", "Drama Pulse")
TAGLINE = os.environ.get("CHANNEL_TAGLINE", "DAILY DRAMA SHORTS")

# Google Drive folders. Root/Incoming/Rendered are rewritten by bootstrap-drive-folders.
DRIVE_ROOT_FOLDER_ID = "1oikuwBzGwwmfZ5_zpleh2J7Wgvo4d-ns"
DRIVE_INCOMING_FOLDER_ID = "1EC9qwY8y1fEaIwTydbsag3qgGYWo4Y19"
DRIVE_RENDERED_FOLDER_ID = "10VAuFOP7VbnSRvQGyU0DuW5MTWeM4vdH"
DRIVE_BRANDING_FOLDER_ID = "12flTcBA_FyOduc9Oqam6dDeogullHa2l"
DRIVE_STATE_FOLDER_ID = "1iC_ePhUNke8MSJmcxATDmueoqjf3iMkH"

# YouTube Data API quota (10,000 units/day by default).
QUOTA_DAILY_LIMIT = int(os.environ.get("YT_DAILY_QUOTA", "10000"))
QUOTA_RESERVED = int(os.environ.get("YT_QUOTA_RESERVED", "500"))
EST_COST_PER_UPLOAD = 1600 + 50 + 25  # videos.insert + thumbnails.set + up to 24 videos.list polls
MAX_UPLOADS_PER_RUN_DEFAULT = int(os.environ.get("MAX_UPLOADS_PER_RUN", "1"))
MAX_SOURCE_BYTES = int(os.environ.get("MAX_SOURCE_BYTES", str(400 * 1024 * 1024)))

# Minimum gap between uploads (hours). Matches the inspiration channel's ~1-2 day cadence.
MIN_UPLOAD_GAP_HOURS = float(os.environ.get("MIN_UPLOAD_GAP_HOURS", "36"))
