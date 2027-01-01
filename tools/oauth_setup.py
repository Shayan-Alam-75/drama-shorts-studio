#!/usr/bin/env python3
"""One-time YouTube OAuth helper.

Starts a loopback listener on http://127.0.0.1:<port>/ and prints the Google
consent URL. After consent it saves the token JSON (including refresh_token),
which is then stored as the GitHub secret YT_OAUTH_JSON (base64).

Usage:
  python tools/oauth_setup.py --client-secret path/to/client_secret.json \
      --token-out path/to/yt_token.json --channel-out path/to/yt_channel.json
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"


def api(path, token=None, method="GET", body=None):
    headers = {"User-Agent": "drama-shorts-studio"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if isinstance(body, dict):
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3" + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(txt)
        except Exception:  # noqa: BLE001
            return e.code, {"raw": txt[:1000]}
    except Exception as e:  # noqa: BLE001
        return 0, {"error": str(e)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--client-secret", required=True)
    ap.add_argument("--token-out", default="yt_token.json")
    ap.add_argument("--channel-out", default="yt_channel.json")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()

    raw = json.load(open(args.client_secret, encoding="utf-8"))
    cs = raw.get("installed") or raw.get("web") or raw
    cid, csec = cs["client_id"], cs["client_secret"]
    redirect = f"http://127.0.0.1:{args.port}/"
    state = "dramashorts"
    auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state,
    })
    done = threading.Event()
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _page(self, msg):
            html = (f"<html><body style='font-family:sans-serif;padding:40px'>"
                    f"<h2>Drama Shorts Studio</h2><p>{msg}</p></body></html>").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def do_GET(self):
            q = urllib.parse.urlparse(self.path)
            if q.path != "/":
                self.send_response(404)
                self.end_headers()
                return
            params = urllib.parse.parse_qs(q.query)
            if params.get("state", [""])[0] != state:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"State mismatch")
                return
            if "error" in params:
                result["error"] = params["error"][0]
                self._page("Authorization failed: " + result["error"])
                done.set()
                return
            code = params.get("code", [""])[0]
            if not code:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"No code")
                return
            data = urllib.parse.urlencode({
                "code": code, "client_id": cid, "client_secret": csec,
                "redirect_uri": redirect, "grant_type": "authorization_code",
            }).encode()
            req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data,
                                         headers={"Content-Type": "application/x-www-form-urlencoded"})
            try:
                tok = json.loads(urllib.request.urlopen(req, timeout=40).read().decode())
            except urllib.error.HTTPError as e:
                result["error"] = e.read().decode("utf-8", "replace")[:1000]
                self._page("Token exchange failed. See the terminal log.")
                done.set()
                return
            tok["client_id"] = cid
            tok["client_secret"] = csec
            tok["obtained_at"] = time.time()
            open(args.token_out, "w", encoding="utf-8").write(json.dumps(tok, indent=2))
            status, info = api("/channels?part=snippet,brandingSettings,statistics,contentDetails&mine=true",
                               tok.get("access_token"))
            open(args.channel_out, "w", encoding="utf-8").write(
                json.dumps({"status": status, "response": info}, indent=2, ensure_ascii=False))
            if status == 200:
                ch = (info.get("items") or [{}])[0]
                title = (ch.get("snippet") or {}).get("title")
                print("CHANNEL_OK", ch.get("id"), title, flush=True)
                self._page(f"Connected: {title}. You can close this tab.")
            else:
                print("API_ERROR", status, json.dumps(info)[:600], flush=True)
                self._page("OAuth worked, but YouTube API returned an error. See the terminal log.")
            done.set()

    srv = HTTPServer(("127.0.0.1", args.port), Handler)
    print("AUTH_URL " + auth_url, flush=True)
    print("READY waiting for consent on " + redirect, flush=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    done.wait(1800)
    srv.shutdown()
    print("DONE", json.dumps({k: v for k, v in result.items() if k != "token"}), flush=True)


if __name__ == "__main__":
    main()
