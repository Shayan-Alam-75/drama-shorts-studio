"""Google Drive helpers using the DRIVE_JSON service account."""
from __future__ import annotations

import io
import json
from pathlib import Path

from .common import decode_env_json, log

SCOPES = ["https://www.googleapis.com/auth/drive"]
FILE_FIELDS = "id,name,mimeType,size,createdTime,modifiedTime,webViewLink"


def build_drive():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    info = decode_env_json("DRIVE_JSON", required=True)
    creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def list_folder(drive, folder_id, mime_prefix=None, page_size=200):
    q = f"'{folder_id}' in parents and trashed = false"
    if mime_prefix:
        q += f" and mimeType contains '{mime_prefix}'"
    out, token = [], None
    while True:
        resp = drive.files().list(
            q=q, fields=f"nextPageToken, files({FILE_FIELDS})", pageSize=page_size,
            pageToken=token, supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute()
        out.extend(resp.get("files", []))
        token = resp.get("nextPageToken")
        if not token:
            break
    return out


def find_child(drive, folder_id, name, mime_prefix=None):
    for f in list_folder(drive, folder_id, mime_prefix=mime_prefix):
        if f.get("name") == name:
            return f
    return None


def ensure_folder(drive, parent_id, name):
    existing = find_child(drive, parent_id, name, mime_prefix="application/vnd.google-apps.folder")
    if existing:
        return existing["id"]
    meta = {"name": name, "mimeType": "application/vnd.google-apps.folder", "parents": [parent_id]}
    resp = drive.files().create(body=meta, fields="id", supportsAllDrives=True).execute()
    log(f"[drive] created folder {name}: {resp['id']}")
    return resp["id"]


def download_bytes(drive, file_id, max_bytes=None):
    request = drive.files().get_media(fileId=file_id, supportsAllDrives=True)
    fh = io.BytesIO()
    downloader = __import__("googleapiclient.http", fromlist=["MediaIoBaseDownload"]).MediaIoBaseDownload(
        fh, request, chunksize=4 * 1024 * 1024
    )
    done = False
    while not done:
        status, done = downloader.next_chunk()
        if max_bytes and fh.tell() > max_bytes:
            raise RuntimeError(f"Drive file {file_id} is larger than allowed limit")
    return fh.getvalue()


def download_json(drive, file_id):
    return json.loads(download_bytes(drive, file_id, max_bytes=2 * 1024 * 1024).decode("utf-8-sig"))


def download_file(drive, file_id, dest, progress=None):
    from googleapiclient.http import MediaIoBaseDownload

    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = drive.files().get_media(fileId=file_id, supportsAllDrives=True)
    with open(dest, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request, chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            status, done = downloader.next_chunk()
            if status and progress:
                progress(round(status.progress() * 100, 1))
    return dest


def upload_file(drive, path, parent_id, name=None, mimetype=None):
    from googleapiclient.http import MediaFileUpload

    path = Path(path)
    meta = {"name": name or path.name, "parents": [parent_id]}
    media = MediaFileUpload(str(path), mimetype=mimetype, chunksize=8 * 1024 * 1024, resumable=path.stat().st_size > 4 * 1024 * 1024)
    resp = drive.files().create(
        body=meta, media_body=media, fields="id,name,webViewLink,size",
        supportsAllDrives=True,
    ).execute()
    log(f"[drive] uploaded {resp.get('name')} -> {resp.get('id')}")
    return resp


def upload_or_replace(drive, path, parent_id, name=None, mimetype=None):
    name = name or Path(path).name
    existing = find_child(drive, parent_id, name)
    if not existing:
        return upload_file(drive, path, parent_id, name=name, mimetype=mimetype)
    from googleapiclient.http import MediaFileUpload

    media = MediaFileUpload(str(path), mimetype=mimetype, resumable=False)
    resp = drive.files().update(
        fileId=existing["id"], media_body=media, fields="id,name,webViewLink,size",
        supportsAllDrives=True,
    ).execute()
    log(f"[drive] updated {name} -> {resp.get('id')}")
    return resp


def move_file(drive, file_id, add_parents=None, remove_parents=None):
    kwargs = {"fileId": file_id, "supportsAllDrives": True, "fields": "id,parents"}
    if add_parents:
        kwargs["addParents"] = add_parents
    if remove_parents:
        kwargs["removeParents"] = remove_parents
    return drive.files().update(**kwargs).execute()


def upload_text(drive, text, parent_id, name, mimetype="text/plain"):
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=Path(name).suffix or ".txt", delete=False, encoding="utf-8") as f:
        f.write(text)
        tmp = f.name
    try:
        return upload_or_replace(drive, tmp, parent_id, name=name, mimetype=mimetype)
    finally:
        try:
            Path(tmp).unlink()
        except OSError:
            pass
