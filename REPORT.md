# Drama Shorts Studio — Report

Repo: https://github.com/Shayan-Alam-75/drama-shorts-studio

Channel: `UCV_zcN-QT7yOop36Y9SU9wg` / `@dramaedits0-l7l`

## 1. Inspirational channel study (@kgf1edit)
Full study: `study/report/report.md` (generated inside GitHub Actions).
- 38.2K subscribers, 31.6M views, 16 Shorts, joined Nov 2026.
- Format: single continuous scene, almost no cuts (0 cuts in 11 of 16), no zooms or beat-synced edits.
- Duration: 38-140 s, median about 85 s.
- Frame: 1080x1920 vertical, 30 fps. Content sits in the middle with black bars top and bottom (0.122 ratio each in 15 of 16).
- Look: warm grade, luma about 0.37, contrast about 0.28, saturation about 0.32-0.39, R/B about 1.15.
- Titles: 80-100 chars, Roman Urdu caption + 2 emojis + `| KGF1 EDITS |` + hashtags.
- Top hashtags: `#foryou #viralvideo #pakistanidrama #viralshorts #shorts #drama`.
- Thumbnails: 1280x720 with a vertical frame over blurred sides and brand mark at top-left.
- Top video: "Saba Qamar Best Scene" (65 s, 23M views) — simple scene, funny caption, no effects.

Our renderer copies this: 1080x1920 30 fps, 1080x1440 picture with 240 px black bars, warm grade, light sharpen, loudness -14 LUFS, Roman Urdu caption + 2 emojis + brand suffix + hashtags.

## 2. Published Short #1
- Video ID: `pql_SwjaorI`
- URL: https://www.youtube.com/shorts/pql_SwjaorI
- Uploaded: 2027-01-02T14:35:03Z, public, channel `UCV_zcN-QT7yOop36Y9SU9wg` (shown as XY GAMING / @dramaedits0-l7l).
- Title: `Mere Paas Tum Ho Best Scene 🤠🤣 | DRAMA PULSE | #merepaastumho #ayezakhan #humtv #foryou #viralvideo`
- Render: 1080x1920, 30 fps, h264/aac, 85.0 s, 23.7 MB, audio mean -17.0 dB. Source: Mere Paas Tum Ho Episode 21 (archive.org), clip 1200-1285 s.
- Thumbnail: `thumbnails.set` returned HTTP 403 forbidden. Custom thumbnails need the channel verified (phone verification) in YouTube Studio.
- **Status: BLOCKED by copyright claim.** The Short page shows `Video unavailable. It was blocked due to the claimed content by ARY Network.` The archive.org copy is an unlicensed re-upload of ARY's episode. Recommend deleting this video in YouTube Studio and using only clips you own or have a licence for.

## 3. Drama source list
Trending dramas requested: Dar-e-Nijaat, Mere Paas Tum Ho, Humsafar, Zindagi Gulzar Hai, Ishq Murshid.

YouTube streams are blocked from GitHub runners (bot check / googlevideo 403). Source clips come from direct file URLs (archive.org) or Google Drive `YT/incoming/`.

First source (in `pipeline/sources.json`):
- Mere Paas Tum Ho — Episode 21 (archive.org item `meraypaastumhoepisode21ayezakhanhumayunsaeedtoppakistanidramayoutube`), 1280x720, 41 min, 240 MB, clip start 1200 s, length 85 s.
- Caption: "Mere Paas Tum Ho Best Scene" + 🤠🤣; tags: mere paas tum ho, ayezakhan, humayun saeed, pakistani drama; credit to HUM TV / original producers.

Other archive.org candidates found: `Humsafar_734` (450x360), `ishq-murshid-pakistan-drama_202610` (1080p episodes, 500-600 MB each).

## 4. Schedule and quota
- Daily schedule: `.github/workflows/daily-shorts.yml`, cron `0 14 * * *` (19:00 Pakistan time).
- Quota guard: 10,000 units/day, reserve 500, 1 upload per run (~1,675 units per upload).

## 5. Failures and fixes
- Drive upload skipped with `Incorrect padding`: caused by base64 decoding of `DRIVE_JSON`. Decoder now repairs padding, accepts URL-safe base64, double base64 and URL-encoded JSON.
- `DRIVE_JSON` secret is currently NOT a service-account key. The runner sees a 47-character value that starts with `DRI`. It must be replaced in GitHub repo settings with the real service-account JSON (raw or base64). Until then the pipeline skips Drive and still uploads to YouTube from manifest sources. See `state/bootstrap.json`.
- `pipeline/bootstrap_drive.py` was missing, so `bootstrap-drive-folders` failed. File is now in the repo. Rerun that workflow after fixing `DRIVE_JSON` to create `incoming/` and `outputs/` in the shared YT folder `11HbBckyD5wLFKKNcRW1QkGzuXV2oT6ku`.
- URL download failed with FileNotFoundError because the destination folder was not created. Fixed in `pipeline/sources.py`.
- Thumbnail upload returned HTTP 403 forbidden (channel not verified for custom thumbnails).
- First uploaded Short is blocked by an ARY Network copyright claim.
- Daily failures are logged to `state/failed.json`; failed sources retry up to 3 times and the pipeline routes around them.

## 6. Audio / video checks before upload
- Source must have a video stream and an audio stream.
- Output validated: 1080x1920, 30 fps, h264, audio stream present, duration matches clip length, audio mean volume not silent (fail below -55 dB).
- Render result written to `out/artifact/meta.json` and `state/processed.json`.

## 7. Manual channel steps (display name locked 24h)
Do these in YouTube Studio > Customization (do not use API for name/description):
1. Channel name suggestion: `Drama Pulse` (or your choice; current API title is `XY GAMING`).
2. Handle: `@dramaedits0-l7l` (already set).
3. Description suggestion: `Daily Pakistani drama Shorts. Best scenes in Roman Urdu. New Short every day. #foryou #pakistanidrama #viralshorts`
4. Keywords suggestion: `pakistani drama, drama shorts, best scene, mere paas tum ho, humsafar, zindagi gulzar hai, ishq murshid, dar e nijaat, viral shorts`
5. Avatar: upload `branding/avatar.png` (1024x1024).
6. Banner: upload `branding/banner.jpg` (2560x1440) or run `branding` workflow with `apply=true`.
7. Watermark: `branding/watermark.png` (300x300).
8. Verify the channel by phone to enable custom thumbnails.
9. Delete the blocked Short `pql_SwjaorI` in YouTube Studio.

## 8. Limits
- YouTube Data API has no pin-comment endpoint; pin manually in Studio.
- Analytics needs `yt-analytics.readonly` scope; current OAuth token has `youtube.force-ssl` only.
- Copyright: unlicensed drama footage triggers Content ID claims and blocks. Use clips you own or have permission for.
