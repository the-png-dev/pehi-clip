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
| **Publications** | Upcoming uploads, history, statuses, cancel/retry, by platform |
| **Settings** | Interface language, AI, YouTube, TikTok, Whisper, editing, diagnostics, commands |

## CLI

```bash
uv run pehi analyze <file-or-url>            # full pipeline
uv run pehi analyze <video> --mock           # no AI (local heuristic)
uv run pehi list                             # projects
uv run pehi show <project>                   # moments + clips
uv run pehi render <project> --all --aspect 9:16
uv run pehi render <project> --all --preset hormozi --animation bounce
uv run pehi clips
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
