# Drama Shorts Studio

Automated YouTube Shorts pipeline for a Pakistani drama edits channel in the
style of **@kgf1edit (KGF 1 EDITS)**. Everything runs on GitHub Actions
(`ubuntu-latest`); source clips, rendered outputs and state are stored in
Google Drive. Nothing needs to render on a local PC.

- Repo: <https://github.com/Shayan-Alam-75/drama-shorts-studio>
- Drive root: <https://drive.google.com/drive/folders/1oikuwBzGwwmfZ5_zpleh2J7Wgvo4d-ns>
  - `incoming/` – drop source drama clips here
  - `rendered/` – rendered Shorts, thumbnails and metadata are archived here
  - `branding/` – banner, avatar, watermark
  - `state/` – mirror of `processed.json` and `quota.json`
- Study report: [`study/report/report.md`](study/report/report.md)

## What the @kgf1edit study found

Metadata came from the public channel and 16 Shorts pages. Visual data came
from YouTube storyboards (~1 frame/second, 101×180). Video and audio streams
are blocked for GitHub runner IPs, so audio, BPM and high-rate motion metrics
could not be measured.

- **Channel snapshot:** 38.2K subscribers, 31,587,493 views, 16 Shorts,
  joined 21 Nov 2026. Uploads ran near-daily from 22 Nov to 20 Dec 2026.
- **Durations:** 38–140 s, median ~85 s. Top 4 outliers: 65 s, 94 s, 140 s, 94 s.
- **Structure:** one continuous scene. Storyboard cut detection found 0 cuts in
  11 of 16 Shorts (max 2). There is no consistent flash, zoom-punch or speed-ramp
  pattern. The hook is the dialogue line and the actor/scene, not fast editing.
- **Layout:** vertical 9:16. In 15 of 16 Shorts, content is 3:4 portrait with
  black bars at top and bottom (~12.2% each, about 240 px at 1920 height).
  One Short filled the whole frame.
- **Look:** slightly warm (R/B ≈ 1.15), moderate contrast (~0.29), medium
  saturation (~0.32–0.39, one clip 0.60). Slightly soft/beauty-filtered.
- **Titles:** Roman Urdu dialogue quote + exactly two emojis + `| KGF1 EDITS |`
  + 3–6 hashtags, 80–100 characters. Common tags: `#foryou`, `#pakistanidrama`,
  `#viralvideo`, `#viralshorts`, `#shorts`, `#drama`. Descriptions repeat the
  title and hashtags; tags field is mostly empty.
- **Thumbnails:** 1280×720 auto style: the 405×720 vertical frame centred over
  a blurred side fill, brand mark at top-left.
- **Outliers:** top 4 are longer (median 94 s vs 79.5 s), slightly higher
  contrast and saturation, and use only two emojis. The main driver is the scene
  itself: Saba Qamar, Sar-e-Rah, Nani Ka Rista, Dr. Ki Digri, Ishq Murshid.

### Source dramas and scenes in the top Shorts

| Short | Views | Source drama | Where it is from |
|---|---:|---|---|
| Saba Qamar Best Scene | 23.0M | Saba Qamar scene | Sar-e-Rah / Pagal Khana / Case No. 9 |
| Sar-e-Rah Drama Best Scene | 3.7M | Sar-e-Rah (ARY Digital, 2023) | ARY Digital official channel |
| Nani Ka Rista Karwa Den | 1.7M | Pakistani drama scene | clip re-upload |
| Apko Dr. Ki Digri Kisne Dedi | 1.3M | Pakistani drama scene | clip re-upload |
| Sereal Best Scene | 0.61M | Sereal / serial scene | clip re-upload |
| Lejao Is Gaddar Ko | 0.42M | Pakistani drama scene | clip re-upload |
| Mujhe Nafrat Hai Inki Sonch Se | 0.30M | Pakistani drama scene | clip re-upload |
| Mera Bat Karne Ka Tarika Yahi Hai | 0.26M | Pakistani drama scene | clip re-upload |

Drama leads for sourcing: **Sar-e-Rah** (ARY Digital; playlist
`PLb2aaNHUy_gFFDhrFUejESIZhAFl4ve-A`, Episode 1 `FIOkTk_ml3w`),
**Ishq Murshid** (Hum TV), **Zabt** (Geo, 2026), **Baylagaam** (Geo),
**Pagal Khana** (Green TV).

> **Copyright:** Most of these Shorts reuse copyrighted drama footage. Only use
> clips you own or have permission/licence to use. Unlicensed re-uploads risk
> copyright strikes and channel termination.

## Pipeline

`pipeline/daily.py` runs from `.github/workflows/daily-shorts.yml`:

1. Reads the Drive `incoming/` folder and `pipeline/sources.json`.
2. Skips already processed clips (`state/processed.json`).
3. Downloads the next clip from Drive to the runner (no local PC bandwidth).
4. Renders 1080×1920, 30 fps H.264/AAC with the studied style (`pipeline/style.json`):
   - 3:4 centre crop (1080×1440) on black bars (240 px top and bottom)
   - light denoise, warm grade, light sharpen
   - brand mark in the top bar
   - original dialogue audio normalised to −14 LUFS
   - default 85 s, max 140 s, min 12 s
5. Generates a 1280×720 thumbnail (centred vertical frame, blurred sides, brand).
6. Uploads with YouTube Data API `videos.insert`, polls processing, then sets
   the thumbnail with `thumbnails.set`.
7. Archives the MP4/thumbnail/metadata to Drive `rendered/`.
8. Updates `state/processed.json` and `state/quota.json`, commits them to the
   repo, and mirrors them to Drive `state/`.

### Add a source clip

1. Put an MP4/MOV (up to 400 MB) in Drive `incoming/`. Use a single scene with
   dialogue, 15–140 s. Prefer a 3:4 or 16:9 source.
2. Name it `Drama Name - Roman Urdu caption #tag.mp4`.
3. Optional sidecar JSON with the same base name for exact control:

```json
{
  "drama": "Sar-e-Rah",
  "caption": "Saba Qamar Best Scene",
  "emoji": "🤣🤠",
  "tags": ["saba qamar", "sar e rah"],
  "hashtags": ["#foryou", "#pakistanidrama"],
  "credit": "ARY Digital – Sar-e-Rah",
  "start": 0,
  "clip_duration": 85,
  "focus_x": 0.5,
  "focus_y": 0.5
}
```

Without a sidecar, the filename is parsed (`Drama Name - Caption`). The title
becomes `Caption <emoji> | DRAMA PULSE | #foryou ...` (up to 100 chars).

### Run now

Actions → **daily-shorts** → Run workflow:

- `dry_run=true` – render only, no upload, no state change
- `synthetic_test=true` – render a generated test clip and validate specs
- `max_uploads` – default 1
- `privacy` – `public`, `unlisted` or `private`

Schedule: daily at 14:00 UTC (19:00 Pakistan time). One upload per day by
default. Quota logic prevents more than ~5 uploads/day (10,000 units/day;
each upload is budgeted at 1,675 units including polling and thumbnail).
`state/quota.json` resets at midnight Pacific Time.

### Secrets

Set in repo Settings → Secrets and variables → Actions:

| Secret | Value |
|---|---|
| `YT_OAUTH_JSON` | base64 (or raw) JSON of the OAuth token: `refresh_token`, `client_id`, `client_secret` |
| `YT_CLIENT_SECRET_JSON` | base64 (or raw) Google OAuth desktop client JSON |
| `DRIVE_JSON` | base64 (or raw) Google service-account JSON (`github-yt@bionic-repeater-519511-j9.iam.gserviceaccount.com`) |

Optional repo variables: `CHANNEL_NAME` (default `Drama Pulse`),
`CHANNEL_TAGLINE` (default `DAILY DRAMA SHORTS`),
`MAX_UPLOADS_PER_RUN` (default 1).

To redo OAuth consent: run `python tools/oauth_setup.py --client-secret
path/to/client_secret.json`, open the printed URL, then upload the token file
contents as `YT_OAUTH_JSON`.

### Branding

- Files: `branding/banner.jpg` (2560×1440, safe area 1235×338 centred),
  `branding/watermark.png` (300×300, <1 MB), `branding/avatar.png` (1024×1024).
- Actions → **branding** → Run workflow applies:
  - `channelBanners.insert` → `channels.update` with
    `brandingSettings.image.bannerExternalUrl`
  - `watermarks.set` (shown from 2 s)
- **Avatar:** the YouTube Data API cannot set a profile picture. Upload
  `branding/avatar.png` manually once in YouTube Studio → Customisation →
  Branding → Picture. A copy is also placed in Drive `branding/`.

### Workflows

| Workflow | Trigger | Purpose |
|---|---|---|
| `daily-shorts` | daily cron + manual | source → render → upload → state |
| `branding` | manual | regenerate and apply banner/watermark, mirror to Drive |
| `study-inspiration` | manual + changes to `study/analyze_channel.py` | re-run the @kgf1edit study and publish `study/report/` |
