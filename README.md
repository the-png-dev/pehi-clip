# 🎬 Pehi-Clip

[![License: MIT](https://img.shields.io/badge/license-MIT-brightgreen?style=flat-square)](LICENSE)
[![Open source](https://img.shields.io/badge/open%20source-yes-blue?style=flat-square)](LICENSE)
[![CI](https://github.com/the-png-dev/pehi-clip/actions/workflows/ci.yml/badge.svg)](https://github.com/the-png-dev/pehi-clip/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab?style=flat-square)](pyproject.toml)

**English** · [Français](README.fr.md)

**Turn livestreams, podcasts, and interviews into short clips — without cutting at random.**

**Pehi-Clip is open source, released under the MIT license.** It does not slice a
video into thirty-second chunks: it transcribes, understands what is being said,
finds the passages that stand on their own, verifies quotes, then builds vertical
subtitled clips. You stay in control: you pick the moments, adjust the cuts, and
start the render.

> The value is not in the ability to cut a video. It is in knowing which parts
> deserve to be cut.

## What you get

- **File or link import** (yt-dlp), ffprobe metadata, 16 kHz audio.
- Local **faster-whisper** transcription with word-level timestamps and caching.
- **DeepSeek via OpenCode Go** analysis in three passes (overlapping blocks,
  completeness check, global ranking), with verified verbatim quotes and
  untruncated sequences.
- Weighted scoring across six criteria, computed server-side.
- **Word- and sentence-anchored cuts**, complete sequences, contextual margins,
  controlled duration.
- ffmpeg editing: 9:16 / 1:1 / 16:9 / 4:5, face reframing (OpenCV), blurred
  background fallback, word-by-word ASS subtitles, hook, watermark, progress bar.
- **Line-by-line subtitle correction** in the editor: word-level edits are
  reapplied on the next render, without retranscribing the video.
- **YouTube and TikTok publishing**: OAuth, resumable upload, native `publishAt`
  on YouTube, a local scheduler and draft mode on TikTok.
- **Motion Studio (full Cinetic Studio v3)**: a brief (plus an optional
  transcript or source project) becomes an editable motion script — brand
  lockup with your logo, kinetic titles, word exchanges, rolls, figures,
  passing words, end cards, and **custom Python scenes written by the AI** with
  the full Cinetic toolkit (Skia/HarfBuzz, OpenCV fx, camera/pose, motion,
  rhythm/audio, study/tempo/review). Media assets (images, videos, audio),
  multi-cue sound mixing, frame previews, brand fonts and editable colors/logo/
  timing/transitions are available from the UI and API.
- **Lyric Studio (Whisper + Cinetic)**: drop a song or voice track and get a
  viral lyric video of the **whole track** — Whisper transcribes word by word,
  lines are grouped and editable, and the Cinetic renderer animates each word
  on the beat with seven visual styles (`viral`, `neon`, `aura`, `punch`,
  `cinema`, `karaoke`, `retro`), procedural backgrounds, audio-reactive
  visualizer, 9:16 / 1:1 / 16:9 formats and frame-accurate word highlighting.
  A waveform studio then lets you edit the lyrics and pick the **sequences to
  keep** (drag on the waveform, resize handles, 15 s hook around the playhead);
  the render concatenates only those passages and remaps the lyrics to them.
- **Bilingual interface (English / French)** with an instant switcher; server
  messages, diagnostics, subtitles presets, and the CLI follow the same choice.
- React interface: dashboard, import, moment cards, editor, settings.
- Async FastAPI (a `jobs` table + worker) and an equivalent Typer CLI.
- Deterministic **`mock` mode**: the whole pipeline works without an AI key.

## Languages

English is the primary language: this README, the fallback interface, the API
messages, and the CLI all start in English.

- The UI detects the browser language (`en`/`fr`), stores the choice in
  `localStorage`, and a switcher sits in the sidebar and in Settings.
- API calls send `Accept-Language`; the stored `ui_language` setting also drives
  background jobs and the CLI.
- `PEHI_LANG=fr` or `pehi --lang fr …` switches the CLI. `--help` follows
  `PEHI_LANG` (Typer freezes it at import).
- AI-generated titles, descriptions, and justifications follow the **transcript
  language**, not the interface language.

## Quick start

Requirements: **Python 3.12+**, [uv](https://docs.astral.sh/uv/), **ffmpeg 7**
with libass/drawtext, **Node 20+**, and ~2 GB free (Whisper model + node_modules).

```bash
cp .env.example .env          # OpenCode Go key, or configure it in Settings
make setup                    # uv sync + npm install
make build                    # compile the interface
uv run pehi serve             # http://127.0.0.1:8720
```

For development, use two terminals:

```bash
uv run pehi serve             # API + worker on :8720
cd web && npm run dev         # interface on :5173 (proxies /api)
```

First run: Whisper downloads the `small` model (~480 MB) on the first
transcription. The cache prevents a second download.

### Docker

```bash
docker build -t pehi-clip .
docker run --rm -p 8720:8720 -v pehi-data:/data pehi-clip
```

Media, the SQLite database, and the Whisper model stay in the `/data` volume.
The image installs ffmpeg with libass and Liberation/DejaVu fonts.

### Wheel

`make wheel` builds the interface, then packages it inside the Python wheel, so
`pip install pehi-clip-*.whl` serves the UI without Node.

## The pipeline

### 1. Import

The original file is **never moved**: a symbolic link is created in
`data/media/<project>/`. A link import goes through yt-dlp (1080p max, no
playlist). ffprobe reads duration, dimensions, and fps; audio is extracted as
mono 16 kHz PCM.

### 2. Transcription

`faster-whisper` runs locally, VAD enabled, `word_timestamps=True`. Each segment
carries its text, bounds, and words. Results are cached by file fingerprint +
model + language.

### 3. Understanding

A four-hour video never goes into a single call:

1. **Windowing**: ~6,000-character blocks, 90 s overlap.
2. **Local pass**: the model returns JSON candidates with a verbatim quote and a
   0–10 score per criterion.
3. **Guardrail**: a quote missing from the block text is rejected. Timecodes do
   not come from the model; they come from the matched segments.
4. **Completeness**: the prompt requires a whole sequence (setup → payoff), and
   a batched pass checks whether the start or end is missing. Needed sentences
   are copied verbatim then anchored; a moment whose complete sequence exceeds
   the budget is dropped, not truncated.
5. **Global pass**: deduplication, ranking, title rewriting. The model sees the
   start and end of each quote and prefers the most complete version of a
   duplicate.
6. **Score computed by us** (never by the model):

| Criterion | Weight |
|---|---:|
| Controversy potential | 20 |
| Emotional intensity | 20 |
| Reaction potential | 20 |
| Originality / surprise | 15 |
| Standalone value | 15 |
| Informative value | 10 |

### 4. Selection

The quote is located word by word in the transcript, then the bounds are
adjusted to the start and end of the actual sentence — even when Whisper split
that sentence across several segments. The `context_before` / `context_after`
provided by the model are anchored and included, and a glued conclusion
(“So…”) is attached to the anecdote. The 0.35 s and 0.6 s margins never spill
onto the neighboring word.

The 12 s minimum is reached by adding whole sentences, never a cut segment. The
target duration stays 90 s; to finish a sentence, a clip may go up to 95 s (the
API and render tolerance). Beyond that, the moment is **dropped**: better to
produce no clip than publish a broken story.

### 5. Editing

A single ffmpeg pass per clip:

- **Framing**: OpenCV face detection on sampled frames, smoothed median
  trajectory, 9:16 crop. If faces are too rare or inconsistent (under 40% of
  frames), the whole frame stays visible over a blurred background: no crop is
  invented from a doubtful detection.
- **Animated ASS subtitles**: 1–5 words per line, the spoken word staged (pop,
  bounce, zoom, shake, karaoke), color / halo / underline highlight,
  bottom-middle-top position, nine presets including `hormozi`, `neon`, and
  `vivid`.
- **Overlay**: hook at the top for 4 s, optional watermark, progress bar.
- **Export**: H.264 yuv420p, AAC 160 k, `loudnorm` -16 LUFS, `+faststart`,
  1080×1920 (or 1080×1080 / 1920×1080 / 1080×1350).

### Dynamic subtitles

The style is set in the editor, with an animated preview before rendering. The
ASS engine adds only one ffmpeg pass: no intermediate frames.

| Preset | Intent |
|---|---|
| `impact` | Uppercase, amber active word, pop |
| `clean` | Lowercase, seafoam green, subtle zoom |
| `punch` | 2 words, coral red, shake |
| `hormozi` | Thick halo, lemon yellow, black outlines |
| `karaoke` | Native `\kf` word-by-word fill |
| `neon` | Cyan halo and glowing zoom |
| `bounce` | Squash / release on every word |
| `cinema` | Sober, underlined, 5 words per line |
| `vivid` | Alternating colors on every word |

Each preset is a baseline; the clip can override the animation, highlight,
position, accent hue, size, and word count. Invalid or out-of-range values fall
back to the preset, never passed as-is to libass.

Subtitles are editable line by line in the editor. Corrections are stored at
word level, so they survive a change in words-per-line, and the render applies
them before the ASS layout.

### 6. YouTube and TikTok publishing (optional)

A rendered clip can be sent to YouTube or TikTok from the editor. The worker
handles it like a render: the `publications` table carries the platform, title,
description, visibility, delivery mode, and deadline.

**YouTube**

1. **OAuth**: Settings → Publishing takes a Google OAuth client ID and secret
   (`youtube.upload` scope + channel read). “Connect YouTube” opens consent; the
   callback lands on `/api/oauth/youtube/callback`. Tokens stay in
   `app_settings` (local database), never in API responses.
2. **Immediate upload**: the video goes out right away, public, unlisted, or
   private.
3. **Scheduling**: the upload starts immediately as private with
   `status.publishAt`; YouTube makes the video public at the chosen time, even if
   Pehi-Clip is stopped. The resumable upload uses 8 MiB chunks and resumes after
   network interruptions.

**TikTok**

1. **OAuth PKCE**: TikTok client key + secret (Login Kit), scopes
   `user.info.basic`, `video.upload`, `video.publish`. The callback lands on
   `/api/oauth/tiktok/callback`. TikTok usually requires an HTTPS redirect URL:
   `TIKTOK_REDIRECT_URI` can point to a tunnel (Cloudflare, ngrok…) while
   Pehi-Clip stays local.
2. **Direct publish** or **draft**: direct mode publishes to the account; draft
   mode drops the MP4 into the TikTok inbox, where you add the cover and finish
   from your phone.
3. **Local scheduling**: TikTok has no `publishAt` equivalent. A scheduled
   publication stays in the database and the worker triggers the upload at the
   deadline. **The server must therefore be running at that time.** Uploads use
   10 MiB chunks (5 MiB minimum) and the final status is polled afterwards
   (`processing` → `published` or `failed`).
4. **Tracking**: the Publications page lists upcoming uploads and history, lets
   you cancel before upload, and retry a failure. A published clip must be
   deleted on the platform: the API does not remove it.

An unaudited TikTok app can only publish directly to private (`SELF_ONLY`); draft
mode bypasses that limit. On YouTube, the API charges 1,600 units per upload out
of the default 10,000 daily units, so **≈ 6 clips/day**. A Google OAuth app in
“test” mode expires its refresh token after 7 days; move it to production (or
reconnect weekly).

### 7. Motion Studio (AI motion design)

Standalone, typography-led films generated from a brief. The AI director writes a
JSON script (scenes, copy, emphasis, palette, transitions), the editor lets you
change every field, and the renderer draws frames with Skia + HarfBuzz before
piping them to ffmpeg. This sits beside the clip pipeline: existing clip renders
are untouched.

- **Brief & context**: title, brief (20–4000 chars), optional pasted
  transcript/notes, or a Pehi-Clip source project (title, best moments,
  transcript excerpt). Format `16:9` (1920×1080), `9:16` (1080×1920) or `1:1`
  (1080×1080), 30 or 60 fps, target duration 4–60 s, curated palette (`midnight`,
  `coral`, `sage`, `amber`, `ink`, `plum`) or auto, optional music upload.
- **Templates**: `brand`, `kinetic_title`, `exchange`, `roll`, `stat`,
  `passing_words`, `end_card` and **`custom`** — a Python scene run in an
  isolated subprocess. `custom` defines optional `setup(ctx)` and
  `render_frame(t, i, ctx)` returning an RGB frame; `ctx` exposes width/height/
  fps/duration/palette, `ctx.assets["name"]`, `ctx.fonts["sans"]`,
  `ctx.logo`, and the full Cinetic toolkit is importable (`from
  pehi.motion.cinetic import lettering, kinetic, fx, stage, motion, rhythm,
  sound, review, study…`). In **Cinetic** mode the AI may mix templates and
  custom scenes; generated code is test-rendered and automatically repaired
  with the AI on errors. **Templates** mode stays available for fast
  typographic films.
- **Brand context & kits**: a film carries a full brand profile (name, baseline,
  positioning, audience, tone, proof points, offers, CTA, legal notice, website,
  links) alongside palette, typography and logo. The AI receives it as
  authoritative context and must not invent claims. The editor has two tabs —
  **Edit** (media + scenes) and **Context & brand** (brief, transcript, brand
  form, logo, palette, typography, kits). Brand kits (`motion_brand_kits`) are
  reusable across films: create one from a film (logo included) or save the
  current film as a kit, then apply it in one click or pick it when creating a
  new film.
- **Automatic AI sourcing**: while planning, the AI art director itself decides
  which extra icons/photos would improve the film, queries the open providers,
  downloads the best match and stores it with its license/attribution — the
  user never has to pick icons. The script then sees the real asset names and
  uses them in custom scenes. `POST /api/motion/{id}/resources/auto` (and the
  **Auto (AI)** button in the media panel) runs the same selection on demand
  for an existing film without regenerating its script; set
  `MOTION_AUTO_RESOURCES=false` to disable automatic sourcing during planning.
- **Web resources & credits**: search and import icons and images from the web
  directly into the film's media library — **Iconify** and **Openverse** and
  **Wikimedia Commons** need no key; **Flaticon** works with an optional API key
  entered in the media panel (stored in `app_settings` or
  `MOTION_FLATICON_API_KEY`, never returned by the API). Direct image/URL import
  is guarded against SSRF (public http/https only, redirects revalidated, size
  limit). Every imported asset keeps its source URL, author, license and
  attribution; the panel can copy a ready-made credits sheet
  (`GET /api/motion/{id}/credits`). You remain responsible for the rights of
  anything you import.
- **Assets & audio**: upload images, videos, audio and SFX (or import them from
  the web) to the film's media library (`motion_assets`); custom scenes read
  them through `ctx.assets`; audio cues (`asset`, `at`, `gain_db`, `loop`) are
  mixed with the music bed in ffmpeg (`amix`, `delay`, `volume`, `loudnorm`).
- **Transitions** (incoming scene): `cut`, `resolution_cut`, `bands`, `seam`,
  `matte`, `rack`, with per-scene duration.
- **Editing**: scene timeline (add, duplicate, reorder, delete, up to 12
  scenes), template or Python code editor, kicker/text/subtext/lines/emphasis,
  background (`auto`, `solid`, `grid`, `glow`), transition, palette swatches
  and hex colors, typography (Inter or Geist + JetBrains Mono), logo
  upload/removal (SVG or PNG), media library, audio cues, per-scene **frame
  preview** (`GET /api/motion/{id}/preview`). Saving marks the film to
  re-render; **Render** saves first if needed.
- **Cinetic tools in CLI**: `pehi motion tempo|study|review <film>` wrap the
  pace/study/export review tools on rendered films; `pehi motion sound`,
  `rhythm`, `listen`, `fx-preview` pass through to the vendored Cinetic
  programs (`sound.py suggest music …`, `rhythm.py`, `listen.py`,
  `fx_preview.py`).
- **Jobs & storage**: `motion_films` table, `motion_plan` and `motion_render`
  jobs in the same SQLite queue/worker, `data/motion/<id>.mp4` + poster. The
  **mock** provider writes a deterministic multi-scene script so the whole
  studio works offline and in tests.
- **CLI**:

```bash
uv run pehi motion create "Launch film for v2: one idea, said faster." \
  --format 9:16 --duration 18 --palette coral --render
uv run pehi motion list
uv run pehi motion show <film>
uv run pehi motion render <film>
uv run pehi motion delete <film>
```

Rendering uses the bundled Inter or Geist + JetBrains Mono variable fonts
(`MOTION_FONT` overrides them), `skia-python`, `uharfbuzz`, `scipy`,
`opencv-python-headless` and `numpy` (prebuilt wheels; Docker installs the Skia
runtime libraries). The full Cinetic Studio v3 toolkit, references and HTML
tools under `src/pehi/motion/cinetic/` are adapted from
[Cinetic Studio](https://github.com/Leonxlnx/cinetic) (MIT © 2026 Leonxlnx);
see `THIRD_PARTY_NOTICES.md`.

### 8. Lyric Studio (viral lyric videos)

A dedicated studio for lyric videos, built on the same Whisper transcription
and Cinetic rendering core. Upload an audio track (MP3, M4A, WAV, AAC, OGG,
FLAC, OPUS) or a video file (its audio is extracted). The **whole track** is
transcribed and rendered by default; tracks are accepted up to
`LYRICS_MAX_DURATION_S` (600 s by default).

- **Whisper word by word**: faster-whisper transcribes with word timestamps,
  apostrophes/hyphenated words/punctuation are reattached, and words are
  grouped into short readable lines (4–5 words) cut on silence and punctuation.
- **Seven visual styles**: `viral` (bold caps, yellow active word, beat bars),
  `neon` (cyan glow, magenta halo), `aura` (pastel blobs, floating words),
  `punch` (cream/coral, slammed words, hard beat), `cinema` (light caps, wide
  tracking, underline), `karaoke` (progressive fill word by word), `retro` (VHS
  scanlines, chromatic split). Each style defines typography, active-word
  animation, background, particles, grain and beat response.
- **Beat & audio reactivity**: Cinetic `rhythm.analyze` supplies the tempo and
  beat grid; the spectrum analyzer and beat pulse drive the background blobs,
  visualizer bars and text pulses. If no pulse is detected, the RMS/low-energy
  envelope takes over.
- **Formats & output**: 9:16 (1080×1920, default), 1:1 (1080×1080), 16:9
  (1920×1080), 30 or 60 fps, H.264 + AAC (loudness normalized to −14 LUFS),
  poster generated from the rendered video.
- **Editing**: after transcription, edit each line's text, start and end time
  (unchanged lines keep their original word timings, changed lines are
  redistributed), switch style/format/fps/language, re-transcribe, then render
  again. Lines can also be typed manually if the audio has no speech.
- **Sequences to keep (studio)**: a waveform timeline shows the audio peaks,
  lyric blocks, sequence blocks and a playhead synced to the audio player.
  Drag on the waveform to keep a passage, move a block, resize its handles (or
  edit start/end numerically), add a 15 s hook around the playhead, or keep
  every sequence empty to use the whole track. Sequences are stored relative to
  the full track; the full-length lyric script is preserved. At render time,
  kept sequences are extracted with ffmpeg, concatenated, the lyrics are
  clipped and remapped to the new timeline, and the audio analysis runs on the
  concatenated track. Changing sequences marks the video to re-render without
  running Whisper again.
- **API / jobs / storage**: `lyric_videos` table, `lyrics_transcribe` and
  `lyrics_render` jobs in the same SQLite queue/worker, files in
  `data/lyrics/<id>/` (`source.*`, `audio.m4a`) and `data/lyrics/<id>.mp4` +
  poster; REST endpoints under `/api/lyrics` (`GET`, `POST` multipart, `PATCH`,
  `POST /render`, `POST /transcribe`, `DELETE`, `GET /file`, `/poster`,
  `/audio`, `/waveform`).
- **CLI**:

```bash
uv run pehi lyrics create song.mp3 --style neon --format 9:16 --render
uv run pehi lyrics create song.mp4 --style karaoke --start 30 --end 55 --no-render
uv run pehi lyrics list
uv run pehi lyrics show <lyric>
uv run pehi lyrics render <lyric>
uv run pehi lyrics delete <lyric>
```

## Interface

![Dashboard](docs/screenshots/tableau-de-bord.png)
![Detected moments](docs/screenshots/passages.png)
![Clip editor](docs/screenshots/editeur.png)

| Screen | Role |
|---|---|
| **Dashboard** | Stats, recent projects, processing state |
| **New project** | File or link drop, title, spoken language |
| **Project** | Progress, moment cards (score, category, quote, justification), filter, transcript, clips |
| **Editor** | Cut points, format, framing, animated subtitles (preset, animation, halo, position, accent), line-by-line subtitle correction, preview, hook, watermark, render, download, **YouTube / TikTok publishing** |
| **Motion** | AI motion-design films: brief, context/transcript, source project, format, duration, fps, palette, optional music |
| **Motion film** | **Edit** (media library with web search/import + credits, scene timeline with template/code, copy, emphasis, duration, transition) and **Context & brand** (brief, transcript, brand profile, logo, palette, typography, kits) tabs; music, render progress, video preview, download, regenerate with an instruction |
| **Lyrics** | Lyric videos: audio/video drop, title, visual style, format, fps, language (whole track by default) |
| **Lyric video** | Waveform studio with **sequences to keep** (drag to keep a passage, handles, 15 s hook, playhead synced to the audio), preview/player, progress; **Lyrics** tab (line editor with timings, add/remove lines) and **Style & format** tab (style, format, fps, language); save, render, re-transcribe, delete |
| **Publications** | Upcoming uploads, history, statuses, cancel/retry, by platform |
| **Settings** | Interface language, AI, YouTube, TikTok, Whisper, editing, diagnostics, commands |

## Landing page

The marketing page lives in [`site/`](site/index.html): a standalone, dependency-free
HTML/CSS/JS page (English / French, self-hosted fonts, no build step, ~120 KB of
CSS + JS). Serve it locally with:

```bash
make site        # http://127.0.0.1:8090
```

## CLI

```bash
uv run pehi analyze <file-or-url>            # full pipeline
uv run pehi analyze <video> --mock           # no AI (local heuristic)
uv run pehi list                             # projects
uv run pehi show <project>                   # moments + clips
uv run pehi render <project> --all --aspect 9:16
uv run pehi render <project> --all --preset hormozi --animation bounce
uv run pehi clips
uv run pehi motion create "<brief>" --format 9:16 --duration 18 --palette coral --render
uv run pehi motion list                      # motion films
uv run pehi motion show <film>               # scenes and transitions
uv run pehi motion render <film>             # render to MP4
uv run pehi lyrics create song.mp3 --style viral --format 9:16 --render
uv run pehi lyrics list                      # lyric videos
uv run pehi lyrics show <lyric>              # timed lines
uv run pehi lyrics render <lyric>            # render to MP4
uv run pehi doctor                           # ffmpeg, AI, Whisper, disk
uv run pehi clean [--all]                    # caches (and media)

PEHI_LANG=fr uv run pehi list                # French output
uv run pehi --lang en list                   # English output
```

## Configuration (`.env`)

| Variable | Default | Role |
|---|---|---|
| `AI_PROVIDER` | `opencode-go` | `opencode-go`, `deepseek`, `custom`, or `mock` |
| `AI_MODEL` | `deepseek-v4.1-flash` | provider model |
| `AI_BASE_URL` | — | free endpoint (`custom` provider) |
| `AI_API_KEY` | — | generic key (`custom` provider) |
| `OPENCODE_API_KEY` | — | OpenCode Go key |
| `DEEPSEEK_API_KEY` | — | direct DeepSeek key |
| `OPENCODE_SESSION` | derived | `x-opencode-session` header |
| `WHISPER_MODEL` | `small` | `tiny`, `base`, `small`, `medium` |
| `WHISPER_DEVICE` | `cpu` | `cpu` or `mps` (experimental, ~2× on M1) |
| `WHISPER_COMPUTE_TYPE` | `int8` | CTranslate2 quantization |
| `LANGUAGE` | `fr` | spoken language; empty = auto-detect |
| `WINDOW_CHARS` / `WINDOW_OVERLAP_S` | 6000 / 90 | analysis windowing |
| `AI_COMPLETENESS_PASS` | `true` | checks starts/ends and adds missing sentences (one extra request) |
| `MAX_MOMENTS` | 12 | moments kept |
| `CLIP_MIN_S` / `CLIP_MAX_S` | 12 / 90 | duration bounds |
| `SUBTITLE_PRESET` | `impact` | default style (`impact`, `clean`, `punch`, `hormozi`, `karaoke`, `neon`, `bounce`, `cinema`, `vivid`) |
| `FONT_FAMILY` | `Helvetica Neue` | libass font |
| `YOUTUBE_CLIENT_ID` / `YOUTUBE_CLIENT_SECRET` | — | Google OAuth client (or Settings → Publishing) |
| `PUBLIC_BASE_URL` | `http://127.0.0.1:8720` | base URL for OAuth redirect URIs |
| `YOUTUBE_CATEGORY_ID` | `22` | YouTube category (22 = People & Blogs) |
| `TIKTOK_CLIENT_KEY` / `TIKTOK_CLIENT_SECRET` | — | TikTok Login Kit client (or Settings → Publishing) |
| `TIKTOK_REDIRECT_URI` | — | explicit TikTok redirect URI (HTTPS, tunnel…) |
| `MOTION_FPS` | `30` | default Motion Studio frame rate (`30` or `60`) |
| `MOTION_DEFAULT_DURATION_S` | `18` | default target duration |
| `MOTION_MIN_DURATION_S` / `MOTION_MAX_DURATION_S` | `4` / `60` | duration bounds |
| `MOTION_FONT` | — | explicit TTF/OTF path; empty = bundled Inter |
| `MOTION_AUDIO_MAX_MB` | `25` | music upload limit |
| `MOTION_ASSET_MAX_MB` | `100` | media asset upload limit (images, videos, audio) |
| `MOTION_SCENE_TIMEOUT_S` | `300` | maximum runtime of a custom scene subprocess |
| `MOTION_AI_MAX_TOKENS` | `7000` | AI output budget in Cinetic mode (custom code) |
| `MOTION_FLATICON_API_KEY` | — | optional Flaticon API key for icon search (can also be entered in the media panel) |
| `MOTION_AUTO_RESOURCES` | `true` | when planning, the AI chooses and fetches useful web icons/images automatically |
| `LYRICS_FPS` | `30` | default Lyric Studio frame rate (`30` or `60`) |
| `LYRICS_MAX_AUDIO_MB` | `80` | lyric source upload limit (audio or video) |
| `LYRICS_MAX_DURATION_S` | `600` | maximum track duration accepted by the Lyric Studio |
| `DATA_DIR` / `DB_PATH` | `data` / `data/pehi.sqlite` | local storage |
| `PEHI_LANG` | — | fallback language for the CLI and API (`en`/`fr`); otherwise the stored UI language |

OpenCode Go requires the `x-opencode-session` header (without it: `400
MissingSessionID`) and bills reasoning tokens. The client sends
`reasoning_effort: "none"` and retries without it if the server refuses.

### Switching AI without restarting

**Settings → Intelligence** lets you choose the provider, model, and key. Four
providers: OpenCode Go, DeepSeek, **OpenAI-compatible** (free URL: OpenRouter,
Groq, Ollama, LM Studio, vLLM…) and offline mode.

- **Load models** calls the endpoint's `GET /models` and feeds the model field (a
  filterable list). OpenCode Go exposes 36 models.
- **Test connection** validates the key without saving.
- The saved configuration is stored in `data/pehi.sqlite` (`app_settings` table),
  **never returned by the API** (only a masked suffix is exposed), and takes
  priority over `.env`. “Back to .env” clears it.
- It is re-read **at the start of every analysis**: no server restart. The
  transcription and clips do not depend on this setting.

Do not share `data/pehi.sqlite` if you stored a key there: it is stored in
plaintext, like a local `.env`.

## Code architecture

```
src/pehi/
├─ api.py            FastAPI, Range streaming, serves the React build
├─ cli.py            Typer/Rich commands
├─ config.py         Settings (pydantic-settings) + provider contracts
├─ ai_config.py      hot AI configuration: database, .env, masking, validation
├─ i18n.py           locale negotiation, EN/FR messages, stored UI language
├─ youtube.py        Google OAuth, resumable upload, publishAt
├─ tiktok.py         PKCE OAuth, direct/inbox init, upload, status
├─ publications.py   OAuth settings, tokens, scheduler, execution
├─ subtitle_editing.py  editable subtitle view (word-level corrections)
├─ db.py             idempotent SQLite schema (WAL)
├─ repo.py           projects / segments / moments / clips / publications
├─ jobs.py           atomic job queue
├─ worker.py         job execution, states, recovery
├─ models.py         Pydantic models (segment, criteria, moment)
├─ motion/
│  ├─ models.py      motion script, scenes, transitions, palette, fonts, audio cues
│  ├─ plan.py        AI direction, normalization, custom-code repair loop
│  ├─ mock.py        offline deterministic script
│  ├─ templates.py   Skia scene templates (+ brand, logo, fonts)
│  ├─ custom.py      custom scene test/preview helpers
│  ├─ custom_runner.py  subprocess runner for Python scenes
│  ├─ assets.py      media validation, storage, metadata/credits, unique names
│  ├─ resources.py   web providers (Iconify/Openverse/Wikimedia/Flaticon), URL import, credits
│  ├─ autoresources.py  AI chooses, downloads and credits useful web assets automatically
│  ├─ fonts.py       Inter/Geist/JetBrains Mono loading
│  ├─ prompts.py     brand-context-aware motion prompts
│  ├─ transitions.py fx compositing between scenes
│  ├─ render.py      Skia/custom frames → ffmpeg, audio mix, poster, preview
│  └─ cinetic/       full Cinetic Studio v3 toolkit (MIT), refs, HTML tools
├─ lyrics/
│  ├─ models.py      lyric script, lines, words, validation
│  ├─ presets.py     7 visual styles, formats, palettes
│  ├─ timeline.py    Whisper words → lines, retiming of edited lines
│  ├─ audio.py       excerpt window, working AAC audio, duration probes
│  └─ render.py      beat/spectrum analysis, Skia lyrics renderer → ffmpeg
├─ ai/
│  ├─ client.py      OpenAI-compatible: OpenCode Go, DeepSeek
│  └─ mock.py        offline heuristic analysis
└─ pipeline/
   ├─ ingest.py      ffprobe, yt-dlp, audio, poster
   ├─ transcribe.py  faster-whisper + cache
   ├─ prompts.py     prompts, JSON schema, scoring grid
   ├─ analyze.py     windows, local/global passes
   ├─ select.py      word/sentence anchoring, completeness, margins, dedupe
   ├─ reframe.py     face detection, crop plan
   ├─ subtitles.py   word-by-word ASS, hook, watermark
   └─ render.py      ffmpeg graph and render
web/src/             React 19 + TypeScript + Tailwind 4, EN/FR dictionaries
```

The worker can run inside the API process (background thread) or separately
(`pehi work`). Replacing SQLite with a real queue (Redis/Celery) touches neither
the engines nor the API: only the `jobs` table implementation changes.

## Tests

```bash
uv run ruff check .
uv run pytest                 # full suite, including three real MP4 renders
cd web && npm run build       # typecheck + build
make check                    # ruff + pytest + React typecheck
```

CI runs ruff, pytest, the React typecheck/build, and the Docker image on every
push and pull request (`.github/workflows/ci.yml`).

Coverage includes: quote location, word and sentence anchoring, starts/ends cut
by Whisper, the “So…” payoff, before/after context, refusing an overlong
sequence, bound merging, the completeness pass, global-pass top-up, non-fatal
analysis window failure, duration and margins, deduplication, windowing,
tolerant model-response parsing, the OpenCode Go contract, ASS, word placement,
import (without moving the file), job lifecycle, full worker pipeline (simulated
transcription), non-fatal render failure, API and Range streaming, reframing
(stable face, inconsistent detections, moving crop without a comma in the ffmpeg
expression), three vertical renders verified with ffprobe, YouTube / TikTok
publications (OAuth URL, token exchange and refresh, PKCE, chunked resumable
upload, quota errors, `publishAt` deadline, TikTok local scheduler, status
polling, non-fatal upload failure for the clip), word-level subtitle edits, and
EN/FR locale negotiation with dictionary parity.

## Measurements on this machine (M1, 8 cores, 16 GB)

| Step | Measurement |
|---|---|
| Whisper `small` int8, VAD, timestamped words | 53 s of audio in **11.1 s** (~4.8× real time) |
| Loading the already-cached model | 1.5 s |
| DeepSeek analysis (1 window + selection + completeness) | ~15–20 s, 2 requests |
| 1080×1920 render of a 28 s clip (veryfast, blurred background) | **11.7 s** |
| Whisper model size on disk | 464 MB |

Extrapolation: a 4 h livestream needs ~50 min of transcription on this Mac, plus
a few minutes of analysis and rendering.

## Known limits

- **No diarization**: `speaker_id` exists but stays empty (pyannote would need a
  Hugging Face token and ~1 GB of models). Reframing follows the dominant face,
  not “who is speaking”.
- **Linear reframing trajectory** between the start and end of the clip, and only
  when detection is reliable. Below 40% of frames with a consistent face, the
  render falls back to a blurred background. A speaker moving back and forth is
  not tracked frame by frame.
- **Subtitle correction**: the editor rewrites whole lines (the API stores the
  correction at word level); retiming an individual word is not exposed in the
  interface.
- **Link import**: only content you have the rights to; the source must stay
  online while it is processed.
- **Speed**: Whisper `small` on this M1 Mac runs at about five times real time
  (measured: 53 s in 11 s). A 4 h livestream needs ~50 min of transcription.
- **Disk**: the Whisper model and clips accumulate; `pehi clean --all` clears
  media without touching the database.
- **Overlong sequences**: a complete story over 95 s (90 s target + 5 s
  tolerance) is dropped rather than cut. To keep it, raise `CLIP_MAX_S` or trim
  it manually in the editor.
- **Scheduled TikTok = server on**: TikTok has no `publishAt`. A scheduled
  publication is triggered by the worker at the deadline; if Pehi-Clip is stopped
  at that moment, the upload waits for the next start. Unaudited TikTok apps are
  limited to private direct posts (use draft mode to publish from the app).
- **YouTube quota**: ≈ 6 uploads/day with the default API quota, and a test-mode
  OAuth app loses its refresh token after 7 days.

## Troubleshooting

| Symptom | Lead |
|---|---|
| `MissingSessionID` | `OPENCODE_API_KEY` missing or wrong provider |
| `key rejected (401/403)` | invalid OpenCode Go key or inactive plan |
| `Insufficient Balance` | direct DeepSeek account with no balance → switch back to `opencode-go` |
| Empty analysis | use `--mock` to check the rest of the pipeline |
| Very slow render | `preset`/`crf` in `.env`, or a clip that is too long |
| Whisper download stuck | retry with `HF_HUB_DISABLE_XET=1` (the plain CDN works better than Xet on some networks) |
| `transcription failed: metadata_errors` | PyAV 19 removed the argument; the project pins `av<17` |
| `not enough disk space` | `uv run pehi clean --all` |
| YouTube: `redirect_uri_mismatch` | the URI shown in Settings must be declared identically in Google Cloud Console |
| YouTube: `quotaExceeded` | API quota reached (~6 uploads/day) — wait until tomorrow or request an increase |
| YouTube: `invalid_grant` on refresh | refresh token expired (test mode, 7 days) — reconnect the account |
| TikTok: `redirect_uri` refused | the URI must be registered in the portal and is usually HTTPS (`TIKTOK_REDIRECT_URI`) |
| TikTok: `scope` / `unauthorized` | add Login Kit + Content Posting API and the scopes, then reconnect |
| TikTok: `spam_risk_too_many_posts` | TikTok publication limit reached — wait |
| TikTok: `privacy_level` refused | unaudited app: publish privately or use draft mode |

## Open source and contributions

Pehi-Clip is **open-source software** distributed under the **MIT license** — see
[LICENSE](LICENSE). In practice, you can:

- use it without limits, including for commercial projects;
- modify and redistribute it;
- self-host it, without depending on a third-party service.

The only condition: keep the copyright notice and permission in copies or
substantial portions of the software.

Contributions are welcome: bugs, ideas, pipeline or interface improvements. Open
an issue to discuss it, then a pull request. Before submitting:

```bash
make check   # ruff + pytest + React typecheck
```

If you publish a modified version, keep the original copyright notice (and, as a
courtesy, a link back to this repository).
