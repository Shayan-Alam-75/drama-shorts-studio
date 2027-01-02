# Drama Shorts Studio — Report

Repo: https://github.com/Shayan-Alam-75/drama-shorts-studio

Channel: `UCV_zcN-QT7yOop36Y9SU9wg` / `@dramaedits0-l7l`

## 1. Inspirational channel (@kgf1edit) — what it really does
Full probe data: `study/report/style_probe.json` (generated inside GitHub Actions).
- 38.8K subscribers, 16 Shorts, joined Nov 21 2026. Titles mix English and Roman Urdu, with some Hindi/Urdu devanagari text and headings in the data.

### Editing style (measured from storyboards)
- **Format**: 1080x1920, 30 fps. The picture is a 3:4 crop in the middle of the 9:16 frame. Black bars top and bottom are 0.122 of the height each in 15 of 16 Shorts (about 236 px each). Our renderer uses 240 px bars each (0.125).
- **Cuts / transitions**: almost none. 0 cuts in 11 of 16 Shorts. The rest have 1–2 cuts over 38–140 s. No zoom punches, no beat-sync, no flash transitions (a few white-flash frames are just scene lighting). It is one continuous scene with a simple cut at the end.
- **Color grade**: warm and natural. Median luma about 0.38, contrast about 0.29, saturation 0.29–0.41, R/B about 1.1–1.4. No heavy filter. Our grade: contrast 1.05, saturation 1.04, warmth 0.04, sharpen 0.4, light denoise.
- **Subtitles / text**: no burned-in fancy subtitles in the probe. Only a small static overlay in the top edge area (persistent top edge fraction about 0.0375) — a brand mark/watermark. We now use only a top-left brand overlay (caption_overlay disabled on 2027-01-02).
- **Duration**: 38–140 s, median about 85 s. We stay at target 50 s, hard cap 58 s, so a claimed Short cannot hit the >60 s global block rule.
- **Titles**: short Roman Urdu caption + 2 emojis + `| KGF1 EDITS |` + hashtags. Top hashtags: `#foryou #viralvideo #pakistanidrama #viralshorts #shorts #drama`.
- **Thumbnails**: 1280x720 with a vertical frame over blurred sides and brand mark top-left.

### Uploading pattern (cadence)
- Upload dates (UTC) in Nov 22 – Dec 15: `11-22, 11-29, 12-01, 12-05, 12-08, 12-13, 12-15`.
- Gaps: 167 h, 65 h, 80 h, 70 h, 137 h, 32 h. Median gap about 80 h (3.3 days).
- Upload hour: mostly 08:30–10:30 PKT (UTC 03:30–05:30); two late-night outliers near 02:00 PKT.
- Over all 16 Shorts (Nov 22 – Dec 20) the average gap is about 1.8 days.

### Our matched settings
- Schedule: `.github/workflows/daily-shorts.yml` cron `30 4 * * *` (09:30 PKT) plus `MIN_UPLOAD_GAP_HOURS=36` guard.
- Plan: batch of 3–4 Shorts per week. If a Short gets a viral spike, pause 3–5 days (like their 137 h gap after the 23M-view Short).
- Quota guard: 10,000 units/day, about 1,675 units per upload.

## 2. Published Shorts and block history
Source: `state/processed.json`, `state/admin_log.json`.

| # | Video ID | Source | Render | Uploaded (UTC) | Status |
|---|---|---|---|---|---|
| 1 | `pql_SwjaorI` | Mere Paas Tum Ho Ep 21 (ARY) | 85 s | 2027-01-02T14:35:03Z | Blocked by ARY Network. Deleted by admin workflow; key reset. |
| 2 | `a3AvcujrD2o` | Mere Paas Tum Ho Ep 21 v2 (ARY) | 50 s, mirror, zoom 1.05, speed 1.03, warm grade, hook caption | 2027-01-02T17:15:11Z | Blocked by ARY Network. Deleted by admin workflow; key reset. |
| 3 | `vaJjROTCELg` | Ishq Murshid Ep 13 (Hum TV) | 45 s, 1080x1920 30 fps h264/aac, audio -16.4 dB, mirror, zoom 1.05, speed 1.03 | 2027-01-02T18:15:22Z | Blocked by Hum Network (within 1 minute). Admin delete + key reset dispatched 2027-01-02T18:20Z. |

Checks done before upload on #3: 1080x1920, 30 fps, h264/aac, 45.0 s, audio mean -16.4 dB (not silent), validation ok. All three uploads were public.

## 3. Why is @kgf1edit not blocked? (findings)
What we could observe:
- Their Short `Yg4aH5J1ezs` ("Ishq Murshid Drama Best Scene", 113 s, Dec 3 2026) is still playable on their channel. It is from the same drama and network (Hum TV) that blocked our 45 s Short.
- Our first two Shorts used the same drama (Mere Paas Tum Ho, ARY) as their top Shorts (e.g. "Tum Wo Karo Jo Tum Karna Chahti Ho", 58 s, 19K views).
- So the difference is NOT the drama, the network, the duration under 60 s, the mirror, the zoom, the speed 1.03, the warm grade, the caption or the title.

What YouTube says about the mechanism:
- A copyright claim is created automatically when a video matches a reference in YouTube's Content ID system. A claim can block, monetize or track, depending on the rights owner's policy.
- Credit, a disclaimer, a few seconds, or a heavy edit do not prevent a match. Only the rights owner's permission or a valid licence does.
- ARY Network and Hum Network both use a block policy for their drama footage. That is why every unlicensed clip from them was blocked within a minute.

What this means:
- kgf1edit most likely has the rights owner's allowance (permission, allow-list or a channel deal) or uses clips the owner lets play (monetize/track instead of block). Claims are private, so their Studio page cannot be checked from outside.
- Their "unique" look is simple: one clean scene, 3:4 in the middle, warm natural color, no effects, no burned subtitles. Editing tricks cannot copy the permission.

Working ways to get a Short that stays playable:
1. Written permission / licence from the network (ARY: web@aryservices.com; Hum TV: info@hum.tv) and ask them to allow-list the channel.
2. Own footage or properly licensed stock/clips (Creative Commons, paid stock, licensed drama clips).
3. Use YouTube's own remake tools (official Shorts remix/Cut from the network's official upload), only where the source allows it.
4. Until one of these exists, any unlicensed Pakistani drama clip will probably be blocked again.

## 4. Drama source list
Trending dramas requested: Dar-e-Nijaat, Mere Paas Tum Ho, Humsafar, Zindagi Gulzar Hai, Ishq Murshid.

YouTube streams are blocked from GitHub runners. Source clips come from direct file URLs (archive.org) or Google Drive `YT/incoming/`.

Current `pipeline/sources.json`:
- `archive:mpth-ep21-scene1` and `archive:mpth-ep21-scene1-v2` — disabled (blocked by ARY).
- `archive:ishq-murshid-ep13-scene1` — enabled; archive.org item `ishq-murshid-pakistan-drama_202610`, file `Ishq Murshid Episode 13.ia.mp4`, 1920x1080, 2037 s, 507 MB, clip start 300 s, length 45 s; caption "Ishq Murshid Best Scene" 🤠🤣; tags: ishq murshid, bilal abbas, durefishan saleem, pakistani drama; credit to HUM TV / original producers.
- Other archive.org candidates: `Humsafar_734` (450x360), `ishq-murshid-pakistan-drama_202610` (other episodes, 500–600 MB each).

## 5. Failures and fixes
- Drive upload skipped: `DRIVE_JSON` secret is not a valid service-account key. The runner sees a 47-character value that starts with `DRI`. Replace it in GitHub repo settings with the real service-account JSON (raw or base64). Until then the pipeline skips Drive and still uploads to YouTube from manifest sources.
- `pipeline/bootstrap_drive.py` was missing; now in the repo. Rerun `bootstrap-drive-folders` after fixing `DRIVE_JSON`.
- URL download FileNotFoundError fixed in `pipeline/sources.py` (folder creation).
- Thumbnail upload returns HTTP 403 forbidden (channel not phone-verified for custom thumbnails).
- Three uploads blocked by Content ID (2 ARY Network, 1 Hum Network) — see section 2. All deleted or delete-requested; keys reset.
- Daily failures are logged to `state/failed.json`; failed sources retry up to 3 times and the pipeline routes around them.

## 6. Audio / video checks before upload
- Source must have a video stream and an audio stream.
- Output validated: 1080x1920, 30 fps, h264, audio stream present, duration matches clip length, duration not over 59.5 s, audio mean volume not silent (fail below -55 dB).
- Render result written to `out/artifact/meta.json` and `state/processed.json`.

## 7. Manual channel steps (display name locked 24h)
Do these in YouTube Studio > Customization (do not use API for name/description):
1. Channel name suggestion: `Drama Pulse` (current API title is `XY GAMING`).
2. Handle: `@dramaedits0-l7l` (already set).
3. Description suggestion: `Daily Pakistani drama Shorts. Best scenes in Roman Urdu. New Short every day. #foryou #pakistanidrama #viralshorts`
4. Keywords suggestion: `pakistani drama, drama shorts, best scene, mere paas tum ho, humsafar, zindagi gulzar hai, ishq murshid, dar e nijaat, viral shorts`
5. Avatar: upload `branding/avatar.png` (1024x1024).
6. Banner: upload `branding/banner.jpg` (2560x1440) or run `branding` workflow with `apply=true`.
7. Watermark: `branding/watermark.png` (300x300).
8. Verify the channel by phone to enable custom thumbnails.
9. Confirm the three blocked Shorts are gone from Studio (admin workflow deletes them; check Content).
10. Contact ARY / Hum TV for clip permission or allow-listing before the next upload.

## 8. Limits
- YouTube Data API has no pin-comment endpoint; pin manually in Studio.
- Analytics needs `yt-analytics.readonly` scope; current OAuth token has `youtube.force-ssl` only.
- Copyright: unlicensed drama footage triggers Content ID blocks from both ARY Network and Hum Network. Edits, mirror, zoom, speed-up, grade and captions do not stop a match. Use clips you own or have permission for.
