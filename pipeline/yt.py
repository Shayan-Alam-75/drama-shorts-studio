"""YouTube Data API v3 helpers: OAuth, upload, poll, thumbs, branding."""
from __future__ import annotations

import os
import time
from pathlib import Path

from .common import decode_env_json, log, run, utc_now

SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]
QUOTA_COST = {
    "videos.insert": 1600,
    "thumbnails.set": 50,
    "videos.list": 1,
    "videos.update": 50,
    "channels.list": 1,
    "channels.update": 50,
    "channelBanners.insert": 50,
    "watermarks.set": 50,
    "playlistItems.list": 1,
}


class QuotaExceeded(RuntimeError):
    pass


class UploadFailed(RuntimeError):
    pass


def _reason(err):
    try:
        return err.error_details[0].get("reason", "")
    except Exception:  # noqa: BLE001
        try:
            content = err.content.decode("utf-8", "replace") if isinstance(err.content, bytes) else str(err.content)
            import json
            data = json.loads(content)
            return (data.get("error", {}).get("errors") or [{}])[0].get("reason", "")
        except Exception:  # noqa: BLE001
            return ""


def get_credentials():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    info = decode_env_json("YT_OAUTH_JSON", required=True)
    client = decode_env_json("YT_CLIENT_SECRET_JSON", required=False)
    if client and "installed" in client:
        client = client["installed"]
    token = info.get("token") or info.get("access_token")
    refresh = info.get("refresh_token")
    client_id = info.get("client_id") or (client or {}).get("client_id")
    client_secret = info.get("client_secret") or (client or {}).get("client_secret")
    if not refresh or not client_id or not client_secret:
        raise RuntimeError("YT_OAUTH_JSON must contain refresh_token, client_id and client_secret")
    creds = Credentials(
        token=token,
        refresh_token=refresh,
        token_uri=info.get("token_uri", "https://oauth2.googleapis.com/token"),
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )
    force = os.environ.get("YT_FORCE_REFRESH") == "1"
    if force or not creds.valid:
        if not creds.refresh_token:
            raise RuntimeError("No refresh token. Run the one-time OAuth setup.")
        creds.refresh(Request())
    return creds


def build_client():
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=get_credentials(), cache_discovery=False)


def get_channel(youtube):
    resp = youtube.channels().list(part="snippet,brandingSettings,statistics,contentDetails", mine=True).execute()
    items = resp.get("items") or []
    if not items:
        raise RuntimeError("No YouTube channel found for this Google account.")
    return items[0]


def upload_video(youtube, video_path, thumbnail_path, title, description, tags, privacy="public",
                 category_id="24", language="ur", progress=None):
    """Upload a video, poll processing, and set the thumbnail. Returns dict."""
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    log(f"[upload] inserting video: {title[:80]}")
    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": [str(t)[:500] for t in (tags or [])][:500],
            "categoryId": str(category_id),
            "defaultLanguage": language,
            "defaultAudioLanguage": language,
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "madeForKids": False,
            "embeddable": True,
            "license": "youtube",
        },
    }
    media = MediaFileUpload(str(video_path), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    retries = 0
    while response is None:
        try:
            status, response = req.next_chunk()
            if status and progress:
                progress(round(status.progress() * 100, 1))
            retries = 0
        except HttpError as e:
            reason = _reason(e)
            if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
                raise QuotaExceeded(f"videos.insert quota error: {reason}") from e
            if e.resp.status in (500, 502, 503, 504, 429) and retries < 5:
                retries += 1
                time.sleep(5 * retries)
                continue
            raise UploadFailed(f"videos.insert failed: HTTP {e.resp.status} {reason}") from e
    video_id = response["id"]
    log(f"[upload] uploaded video id: {video_id}")

    # Poll processing
    processed = False
    info = {}
    for i in range(24):
        try:
            listing = youtube.videos().list(part="status,processingDetails,snippet", id=video_id).execute()
        except HttpError as e:
            reason = _reason(e)
            if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
                raise QuotaExceeded(f"videos.list quota error: {reason}") from e
            raise
        items = listing.get("items") or []
        if not items:
            time.sleep(5)
            continue
        info = items[0]
        st = info.get("status", {})
        pd = info.get("processingDetails", {})
        upload_status = st.get("uploadStatus")
        proc_status = pd.get("processingStatus")
        log(f"[upload] poll {i + 1}: uploadStatus={upload_status} processingStatus={proc_status} privacy={st.get('privacyStatus')}")
        if upload_status in ("processed", "uploaded") and proc_status in (None, "succeeded", "processing"):
            if upload_status == "processed" or proc_status == "succeeded":
                processed = True
                break
            if i >= 5 and proc_status == "processing":
                # Video is watchable while processing finishes; keep waiting a little more, then accept.
                pass
        if upload_status == "failed" or proc_status in ("failed", "terminated"):
            raise UploadFailed(f"YouTube processing failed: {st} {pd}")
        time.sleep(10)
    if not processed:
        log("[upload] WARNING: processing not confirmed as succeeded within poll window; continuing")

    thumb_ok = False
    thumb_error = ""
    if thumbnail_path and Path(thumbnail_path).exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail_path), mimetype="image/jpeg", chunksize=-1),
            ).execute()
            thumb_ok = True
            log("[upload] thumbnail set")
        except HttpError as e:
            reason = _reason(e)
            thumb_error = f"HTTP {e.resp.status} {reason}"
            log("[upload] thumbnail set failed:", thumb_error)
            if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
                raise QuotaExceeded(f"thumbnails.set quota error: {reason}") from e
    return {
        "video_id": video_id,
        "url": f"https://www.youtube.com/shorts/{video_id}",
        "watch_url": f"https://www.youtube.com/watch?v={video_id}",
        "thumbnail_set": thumb_ok,
        "thumbnail_error": thumb_error,
        "privacy": (info.get("status") or {}).get("privacyStatus", privacy),
        "uploaded_at": utc_now(),
    }


def upload_banner(youtube, path, channel_id, channel_title="", channel_description=""):
    from googleapiclient.http import MediaFileUpload
    mime = "image/png" if str(path).lower().endswith(".png") else "image/jpeg"
    log("[branding] channelBanners.insert", path)
    resp = youtube.channelBanners().insert(
        body={}, media_body=MediaFileUpload(str(path), mimetype=mime)
    ).execute()
    url = resp.get("url")
    if not url:
        raise RuntimeError(f"channelBanners.insert returned no url: {resp}")
    log("[branding] banner url:", url[:90] + "...")
    body = {
        "id": channel_id,
        "brandingSettings": {
            "channel": {"title": channel_title, "description": channel_description},
            "image": {"bannerExternalUrl": url},
        },
    }
    try:
        youtube.channels().update(part="brandingSettings", body=body).execute()
    except Exception as e:  # noqa: BLE001
        log("[branding] channels.update with channel fields failed, retrying image-only:", str(e)[:250])
        body = {"id": channel_id, "brandingSettings": {"image": {"bannerExternalUrl": url}}}
        youtube.channels().update(part="brandingSettings", body=body).execute()
    log("[branding] banner applied")
    return url


def set_watermark(youtube, path, channel_id, offset_ms=2000):
    from googleapiclient.http import MediaFileUpload
    log("[branding] watermarks.set", path)
    body = {
        "timing": {"type": "offsetFromStart", "offsetMs": int(offset_ms)},
        "targetChannelId": channel_id,
    }
    resp = youtube.watermarks().set(
        channelId=channel_id, body=body,
        media_body=MediaFileUpload(str(path), mimetype="image/png"),
    ).execute()
    log("[branding] watermark applied:", str(resp)[:200])
    return resp
