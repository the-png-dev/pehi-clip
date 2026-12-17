import { getLocale, translate } from "../i18n/core";

export type ProjectStatus = "queued" | "processing" | "ready" | "failed";

export interface Project {
  id: string;
  title: string;
  source_kind: "file" | "url";
  source_url: string;
  duration: number;
  width: number;
  height: number;
  fps: number;
  language: string;
  transcript_lang: string;
  status: ProjectStatus;
  stage: string;
  progress: number;
  error: string;
  created_at: string;
  updated_at: string;
  moments_count?: number;
  clips_count?: number;
  clips_ready?: number;
  video_url: string;
  poster_url: string;
  duration_clock: string;
}

export interface Moment {
  id: string;
  project_id: string;
  position: number;
  title: string;
  description: string;
  category: string;
  start_time: number;
  end_time: number;
  score: number;
  criteria: Record<string, number>;
  justification: string;
  quote: string;
  context_before: string;
  context_after: string;
  standalone: boolean;
  selected: boolean;
  created_at: string;
  poster_url: string;
  start_clock: string;
  end_clock: string;
  duration: number;
}

export type SubtitleAnimation = "none" | "pop" | "bounce" | "zoom" | "shake" | "karaoke";
export type SubtitleHighlight = "color" | "halo" | "underline" | "none";
export type SubtitlePosition = "bottom" | "middle" | "top";

export interface SubtitleStyle {
  animation?: SubtitleAnimation | string;
  highlight?: SubtitleHighlight | string;
  position?: SubtitlePosition | string;
  active?: string;
  palette?: string[];
  size?: number;
  max_words?: number;
  max_chars?: number;
  uppercase?: boolean;
  bold?: boolean;
  emphasis?: boolean;
  halo?: string;
  halo_w?: number;
  active_scale?: number;
  spacing?: number;
}

export interface SubtitlePreset {
  id: string;
  label: string;
  description: string;
  animation: SubtitleAnimation;
  highlight: SubtitleHighlight;
  position: SubtitlePosition;
  uppercase: boolean;
  bold: boolean;
  max_words: number;
  max_chars: number;
  size: number;
  emphasis: boolean;
  colors: { primary: string; active: string; outline: string; halo: string };
  palette: string[];
}

export interface ClipStyle {
  subtitle_preset?: string;
  progress_bar?: boolean;
  hook?: string;
  watermark?: string;
  font?: string;
  subtitle_style?: SubtitleStyle;
}

export interface Clip {
  id: string;
  project_id: string;
  moment_id: string;
  title: string;
  start_time: number;
  end_time: number;
  aspect: string;
  reframe: string;
  style: ClipStyle;
  status: "draft" | "queued" | "rendering" | "ready" | "failed";
  output_url: string;
  poster_url: string;
  duration: number;
  error: string;
  created_at: string;
  updated_at: string;
  rendered_at: string;
  start_clock: string;
  end_clock: string;
}

export type MotionTemplateId =
  | "kinetic_title"
  | "brand"
  | "exchange"
  | "roll"
  | "stat"
  | "passing_words"
  | "end_card"
  | "custom";

export type MotionFontId = "inter" | "geist";

export type MotionTransitionId =
  | "cut"
  | "resolution_cut"
  | "bands"
  | "seam"
  | "matte"
  | "rack";

export type MotionGround = "auto" | "solid" | "grid" | "glow";

export interface MotionPalette {
  id: string;
  ground: string;
  ink: string;
  accent: string;
}

export interface MotionTransition {
  type: MotionTransitionId;
  duration: number;
}

export interface MotionScene {
  id: string;
  template: MotionTemplateId;
  duration: number;
  text: string;
  kicker: string;
  subtext: string;
  lines: string[];
  emphasis: string[];
  ground: MotionGround;
  code?: string;
  transition: MotionTransition;
}

export interface AudioCue {
  asset: string;
  at: number;
  gain_db: number;
  loop: boolean;
}

export interface MotionScript {
  title: string;
  logline: string;
  language: string;
  font: MotionFontId;
  palette: MotionPalette;
  audio: AudioCue[];
  scenes: MotionScene[];
}

export type MotionStatus =
  | "draft"
  | "planning"
  | "planned"
  | "rendering"
  | "ready"
  | "failed";

export interface BrandContext {
  name: string;
  baseline: string;
  positioning: string;
  audience: string;
  tone: string;
  proof_points: string[];
  offers: string[];
  cta: string;
  legal: string;
  website: string;
  links: string[];
}

export interface BrandKit {
  id: string;
  name: string;
  brand: BrandContext;
  palette: Partial<MotionPalette>;
  font: MotionFontId | string;
  logo_url: string;
  created_at: string;
  updated_at: string;
}

export interface ResourceResult {
  provider: "iconify" | "flaticon" | "openverse" | "wikimedia" | string;
  id: string;
  title: string;
  kind: "icon" | "image" | string;
  preview_url: string;
  license: string;
  license_url?: string;
  author: string;
  source_url: string;
  attribution: string;
  width?: number;
  height?: number;
}

export interface MotionProviderInfo {
  id: string;
  kind: "icons" | "images" | string;
  configured: boolean;
}

export interface MotionAsset {
  id: string;
  motion_id: string;
  name: string;
  kind: "image" | "video" | "audio" | string;
  mime: string;
  width: number;
  height: number;
  duration: number;
  size: number;
  source?: string;
  source_url?: string;
  license?: string;
  license_url?: string;
  author?: string;
  attribution?: string;
  created_at: string;
  url: string;
}

export interface MotionFilm {
  id: string;
  title: string;
  brief: string;
  context: string;
  language: string;
  format: string;
  duration_s: number;
  fps: number;
  palette_id: string;
  source_project_id: string;
  mode: "templates" | "cinetic";
  brand: BrandContext;
  brand_kit_id: string;
  script: MotionScript | null;
  status: MotionStatus;
  stage: string;
  progress: number;
  error: string;
  duration: number;
  total_duration: number;
  has_audio: boolean;
  audio_url: string;
  has_logo: boolean;
  logo_url: string;
  output_url: string;
  poster_url: string;
  created_at: string;
  updated_at: string;
  rendered_at: string;
}

export interface MotionFilmPayload {
  film: MotionFilm;
  job: Job | null;
  assets: MotionAsset[];
}

export interface MotionTemplateInfo {
  id: MotionTemplateId;
  fields: string[];
  min_duration: number;
  max_duration: number;
  label_key: string;
  description_key: string;
  label: string;
  description: string;
  example: Record<string, unknown>;
}

export interface MotionFormatInfo {
  id: string;
  width: number;
  height: number;
  label_key: string;
  label: string;
}

export interface MotionPaletteInfo extends MotionPalette {
  label_key?: string;
  label: string;
}

export interface MotionTransitionInfo {
  id: MotionTransitionId;
  label_key: string;
  label: string;
}

export interface MotionSettings {
  formats: MotionFormatInfo[];
  fps: number[];
  palettes: MotionPaletteInfo[];
  templates: MotionTemplateInfo[];
  transitions: MotionTransitionInfo[];
  grounds: MotionGround[];
  fonts: { id: MotionFontId; label: string }[];
  defaults: {
    format: string;
    fps: number;
    duration_s: number;
    min_duration_s: number;
    max_duration_s: number;
    min_scene_s?: number;
    max_scene_s?: number;
    max_scenes?: number;
  };
  max_audio_mb: number;
  asset_max_mb?: number;
  providers?: MotionProviderInfo[];
  resources_enabled?: boolean;
}

export interface LyricWord {
  text: string;
  start: number;
  end: number;
}

export interface LyricLine {
  text: string;
  start: number;
  end: number;
  words: LyricWord[];
}

export interface LyricScript {
  title: string;
  language: string;
  style: string;
  duration: number;
  bpm: number;
  lines: LyricLine[];
}

export type LyricStatus =
  | "queued"
  | "processing"
  | "planned"
  | "rendering"
  | "ready"
  | "failed";

export interface LyricSequence {
  start: number;
  end: number;
}

export interface LyricVideo {
  id: string;
  title: string;
  language: string;
  detected_language: string;
  format: string;
  fps: number;
  style: string;
  start_s: number;
  end_s: number;
  duration_s: number;
  sequences: LyricSequence[];
  has_sequences: boolean;
  render_duration: number;
  script: LyricScript | null;
  status: LyricStatus;
  stage: string;
  progress: number;
  error: string;
  duration: number;
  line_count: number;
  word_count: number;
  has_audio: boolean;
  audio_url: string;
  output_url: string;
  poster_url: string;
  created_at: string;
  updated_at: string;
  rendered_at: string;
}

export interface LyricPayload {
  lyric: LyricVideo;
  job: Job | null;
}

export interface LyricStyleColors {
  ground: string;
  ink: string;
  accent: string;
  accent2: string;
  outline: string;
}

export interface LyricStyleInfo {
  id: string;
  label: string;
  description: string;
  colors: LyricStyleColors;
  animation: string;
  uppercase: boolean;
  font: string;
  max_words: number;
  max_chars: number;
}

export interface LyricFormatInfo {
  id: string;
  width: number;
  height: number;
  label: string;
}

export interface LyricSettings {
  styles: LyricStyleInfo[];
  formats: LyricFormatInfo[];
  fps: number[];
  defaults: { style: string; format: string; fps: number };
  max_audio_mb: number;
  max_duration_s: number;
}

export interface LyricLinePatch {
  text: string;
  start: number;
  end: number;
}

export interface LyricPatchBody {
  title?: string;
  style?: string;
  format?: string;
  fps?: number;
  language?: string;
  sequences?: LyricSequence[];
  lines?: LyricLinePatch[];
}

export interface Job {
  id: string;
  kind:
    | "analyze"
    | "render"
    | "publish"
    | "motion_plan"
    | "motion_render"
    | "lyrics_transcribe"
    | "lyrics_render";
  project_id: string | null;
  motion_id?: string | null;
  lyric_id?: string | null;
  clip_id: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  stage: string;
  progress: number;
  message: string;
  error: string;
  created_at: string;
  started_at: string;
  finished_at: string;
}

export type PublicationStatus =
  | "queued"
  | "uploading"
  | "processing"
  | "uploaded"
  | "scheduled"
  | "published"
  | "failed"
  | "cancelled";

export type PublicationPlatform = "youtube" | "tiktok";

export interface Publication {
  id: string;
  clip_id: string;
  clip_title: string;
  project_id: string;
  project_title: string;
  platform: PublicationPlatform;
  title: string;
  description: string;
  tags: string[];
  privacy: "public" | "unlisted" | "private" | "friends" | string;
  mode: "now" | "schedule" | string;
  delivery: "direct" | "draft" | string;
  publish_at: string;
  status: PublicationStatus;
  video_id: string;
  video_url: string;
  channel: string;
  error: string;
  created_at: string;
  updated_at: string;
  uploaded_at: string;
}

export interface PublicationCreate {
  clip_id: string;
  platform?: PublicationPlatform;
  title: string;
  description?: string;
  tags?: string[];
  mode: "now" | "schedule";
  publish_at?: string | null;
  privacy?: "public" | "unlisted" | "private" | "friends";
  delivery?: "direct" | "draft";
}

export interface OAuthSettings {
  configured: boolean;
  client_id: string;
  client_secret_set: boolean;
  client_secret_hint: string;
  connected: boolean;
  account: string;
  account_id: string;
  redirect_uri: string;
  source: "database" | "environnement";
  channel?: string;
  channel_id?: string;
  account_username?: string;
}

export type YoutubeSettings = OAuthSettings;
export type TiktokSettings = OAuthSettings;

export interface Stats {
  projects: number;
  total_duration: number;
  moments: number;
  clips: number;
  clips_ready: number;
  processing: number;
}

export interface ProjectsPayload {
  projects: Project[];
  stats: Stats;
}

export interface ProjectPayload {
  project: Project;
  moments: Moment[];
  clips: Clip[];
  job: Job | null;
}

export interface ClipPayload {
  clip: Clip;
  project: Project;
  moments: Moment[];
  subtitles: { start_time: number; end_time: number; text: string }[];
  job: Job | null;
}

export interface ClipSubtitleLine {
  start: number;
  end: number;
  text: string;
  source_text: string;
  edited: boolean;
}

export interface ClipSubtitleEdit {
  start: number;
  end: number;
  text: string;
}

export interface ClipSubtitlesPayload {
  lines: ClipSubtitleLine[];
  edits: ClipSubtitleEdit[];
  edited: boolean;
}

export interface TranscriptPayload {
  total: number;
  segments: {
    idx: number;
    start_time: number;
    end_time: number;
    text: string;
    speaker_id: string;
    start_clock: string;
    end_clock: string;
  }[];
}

export interface AiProvider {
  id: string;
  label: string;
  default_base_url: string;
  default_model: string;
  key_required: boolean;
  session_header: boolean;
}

export interface AiSettings {
  provider: string;
  model: string;
  base_url: string;
  configured: boolean;
  error: string;
  api_key_set: boolean;
  api_key_hint: string;
  source: "database" | "environnement";
  allow_url_import?: boolean;
  providers: AiProvider[];
}

export interface AiPatch {
  provider: string;
  model: string;
  base_url: string;
  api_key?: string | null;
  clear_api_key?: boolean;
}

export interface AppSettings {
  ai: AiSettings;
  publications: { youtube: YoutubeSettings; tiktok: TiktokSettings };
  whisper: {
    model: string;
    device: string;
    compute_type: string;
    downloaded: boolean;
    size_mb: number;
  };
  aspects: string[];
  reframes: string[];
  subtitle_presets: string[];
  subtitle_presets_detail: SubtitlePreset[];
  subtitle_animations: SubtitleAnimation[];
  subtitle_highlights: SubtitleHighlight[];
  subtitle_positions: SubtitlePosition[];
  clip_min_s: number;
  clip_max_s: number;
  max_moments: number;
  data_dir: string;
  defaults: { aspect: string; reframe: string; subtitle_preset: string; font: string };
  motion: MotionSettings;
  lyrics: LyricSettings;
}

export interface DoctorPayload {
  ok: boolean;
  checks: { label: string; ok: boolean; detail: string }[];
  ai: { provider: string; model: string; detail: string; ok: boolean };
}

const BASE = "";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!(init?.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("Accept-Language", getLocale());
  const response = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!response.ok) {
    let detail = translate("common.error", { status: response.status });
    try {
      const data = await response.json();
      if (typeof data?.detail === "string") detail = data.detail;
      else if (Array.isArray(data?.detail)) {
        const messages = data.detail
          .map((item: { msg?: string }) => item?.msg)
          .filter((msg: unknown): msg is string => typeof msg === "string");
        detail = messages.length ? messages.join(" · ") : translate("common.invalidData");
      }
    } catch {
      /* non-JSON response */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

async function requestText(path: string): Promise<string> {
  const headers = new Headers();
  headers.set("Accept-Language", getLocale());
  const response = await fetch(`${BASE}${path}`, { headers });
  if (!response.ok) {
    let detail = `Error ${response.status}`;
    try {
      const data = await response.json();
      if (typeof data?.detail === "string") detail = data.detail;
    } catch {
      /* non-JSON error */
    }
    throw new Error(detail);
  }
  return response.text();
}

export const api = {
  projects: () => request<ProjectsPayload>("/api/projects"),
  project: (id: string) => request<ProjectPayload>(`/api/projects/${id}`),
  createProject: (form: FormData) =>
    request<{ project: Project; job: Job }>("/api/projects", { method: "POST", body: form }),
  deleteProject: (id: string) =>
    request<{ ok: boolean }>(`/api/projects/${id}`, { method: "DELETE" }),
  relaunchAnalysis: (id: string) =>
    request<{ project: Project; job: Job }>(`/api/projects/${id}/analyze`, { method: "POST" }),
  transcript: (id: string, offset = 0, limit = 300) =>
    request<TranscriptPayload>(`/api/projects/${id}/transcript?offset=${offset}&limit=${limit}`),
  patchMoment: (id: string, body: Partial<Pick<Moment, "selected" | "title" | "start_time" | "end_time" | "category">>) =>
    request<Moment>(`/api/moments/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  createClip: (projectId: string, body: { moment_id: string; aspect?: string; reframe?: string; auto_render?: boolean; style?: ClipStyle }) =>
    request<{ clip: Clip; job: Job | null }>(`/api/projects/${projectId}/clips`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  clip: (id: string) => request<ClipPayload>(`/api/clips/${id}`),
  patchClip: (id: string, body: Partial<Pick<Clip, "title" | "start_time" | "end_time" | "aspect" | "reframe" | "style">>) =>
    request<Clip>(`/api/clips/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  renderClip: (id: string) =>
    request<{ clip: Clip; job: Job }>(`/api/clips/${id}/render`, { method: "POST" }),
  deleteClip: (id: string) => request<{ ok: boolean }>(`/api/clips/${id}`, { method: "DELETE" }),
  clipSubtitles: (id: string) =>
    request<ClipSubtitlesPayload>(`/api/clips/${id}/subtitles`),
  saveClipSubtitles: (id: string, edits: ClipSubtitleEdit[]) =>
    request<ClipSubtitlesPayload>(`/api/clips/${id}/subtitles`, {
      method: "PUT",
      body: JSON.stringify({ edits }),
    }),
  resetClipSubtitles: (id: string) =>
    request<ClipSubtitlesPayload>(`/api/clips/${id}/subtitles`, { method: "DELETE" }),
  settings: () => request<AppSettings>("/api/settings"),
  updateAi: (body: AiPatch) =>
    request<{ ai: AiSettings; effective: { provider: string; model: string; base_url: string } }>(
      "/api/settings/ai",
      { method: "PUT", body: JSON.stringify(body) },
    ),
  resetAi: () =>
    request<{ ai: AiSettings }>("/api/settings/ai", { method: "DELETE" }),
  testAi: (body?: AiPatch) =>
    request<{ ok: boolean; detail: string; provider: string; model: string }>(
      "/api/settings/ai/test",
      { method: "POST", body: JSON.stringify(body ?? {}) },
    ),
  aiModels: (body?: AiPatch) =>
    request<{ models: string[]; provider: string }>("/api/settings/ai/models", {
      method: "POST",
      body: JSON.stringify(body ?? {}),
    }),
  doctor: (force = false) => request<DoctorPayload>(`/api/doctor${force ? "?force=true" : ""}`),
  publications: (params: { clip_id?: string; project_id?: string; platform?: PublicationPlatform; limit?: number } = {}) => {
    const search = new URLSearchParams();
    if (params.clip_id) search.set("clip_id", params.clip_id);
    if (params.project_id) search.set("project_id", params.project_id);
    if (params.platform) search.set("platform", params.platform);
    if (params.limit) search.set("limit", String(params.limit));
    const query = search.size ? `?${search.toString()}` : "";
    return request<{
      publications: Publication[];
      youtube: YoutubeSettings;
      tiktok: TiktokSettings;
    }>(`/api/publications${query}`);
  },
  createPublication: (body: PublicationCreate) =>
    request<{ publication: Publication; job: Job | null }>("/api/publications", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  retryPublication: (id: string) =>
    request<{ publication: Publication; job: Job }>(`/api/publications/${id}/retry`, {
      method: "POST",
    }),
  cancelPublication: (id: string) =>
    request<{ ok: boolean; publication: Publication }>(`/api/publications/${id}`, {
      method: "DELETE",
    }),
  updateYoutube: (body: {
    client_id: string;
    client_secret?: string | null;
    clear_client_secret?: boolean;
  }) =>
    request<{ youtube: YoutubeSettings }>("/api/settings/youtube", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  resetYoutube: (forget = false) =>
    request<{ youtube: YoutubeSettings }>(`/api/settings/youtube?forget=${forget}`, {
      method: "DELETE",
    }),
  youtubeAuthUrl: () => request<{ url: string }>("/api/oauth/youtube/start"),
  updateTiktok: (body: {
    client_key: string;
    client_secret?: string | null;
    clear_client_secret?: boolean;
  }) =>
    request<{ tiktok: TiktokSettings }>("/api/settings/tiktok", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  resetTiktok: (forget = false) =>
    request<{ tiktok: TiktokSettings }>(`/api/settings/tiktok?forget=${forget}`, {
      method: "DELETE",
    }),
  tiktokAuthUrl: () => request<{ url: string }>("/api/oauth/tiktok/start"),
  motionFilms: () => request<{ films: MotionFilm[] }>("/api/motion"),
  motionFilm: (id: string) => request<MotionFilmPayload>(`/api/motion/${id}`),
  createMotion: (body: {
    brief: string;
    title?: string;
    context?: string;
    language?: string;
    format: string;
    duration_s: number;
    fps: number;
    palette_id?: string;
    source_project_id?: string;
    mode?: "templates" | "cinetic";
    brand_kit_id?: string;
    brand?: BrandContext | null;
    auto_plan?: boolean;
  }) =>
    request<{ film: MotionFilm; job: Job | null }>("/api/motion", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  patchMotion: (
    id: string,
    body: Partial<{
      title: string;
      brief: string;
      context: string;
      format: string;
      duration_s: number;
      fps: number;
      palette_id: string;
      mode: "templates" | "cinetic";
      brand: BrandContext;
      script: MotionScript;
    }>,
  ) =>
    request<MotionFilm>(`/api/motion/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  planMotion: (id: string, instruction = "") =>
    request<MotionFilmPayload>(`/api/motion/${id}/plan`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),
  renderMotion: (id: string) =>
    request<MotionFilmPayload>(`/api/motion/${id}/render`, { method: "POST" }),
  deleteMotion: (id: string) =>
    request<{ ok: boolean }>(`/api/motion/${id}`, { method: "DELETE" }),
  uploadMotionAudio: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ film: MotionFilm }>(`/api/motion/${id}/audio`, {
      method: "POST",
      body: form,
    });
  },
  deleteMotionAudio: (id: string) =>
    request<{ film: MotionFilm }>(`/api/motion/${id}/audio`, { method: "DELETE" }),
  uploadMotionLogo: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ film: MotionFilm }>(`/api/motion/${id}/logo`, {
      method: "POST",
      body: form,
    });
  },
  deleteMotionLogo: (id: string) =>
    request<{ film: MotionFilm }>(`/api/motion/${id}/logo`, { method: "DELETE" }),
  uploadMotionAsset: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ film: MotionFilm; asset: MotionAsset; assets: MotionAsset[] }>(
      `/api/motion/${id}/assets`,
      { method: "POST", body: form },
    );
  },
  deleteMotionAsset: (id: string, assetId: string) =>
    request<{ film: MotionFilm; assets: MotionAsset[] }>(
      `/api/motion/${id}/assets/${assetId}`,
      { method: "DELETE" },
    ),
  motionPreviewUrl: (id: string, scene: number, t?: number) => {
    const params = new URLSearchParams({ scene: String(scene), _: String(Date.now()) });
    if (t !== undefined) params.set("t", String(t));
    return `/api/motion/${id}/preview?${params.toString()}`;
  },
  searchMotionResources: (provider: string, q: string, limit = 12) => {
    const params = new URLSearchParams({
      provider,
      q,
      limit: String(limit),
    });
    return request<{ provider: string; query: string; results: ResourceResult[] }>(
      `/api/motion/resources/search?${params.toString()}`,
    );
  },
  importMotionResource: (
    id: string,
    body: { provider: string; id: string; color?: string; name?: string },
  ) =>
    request<{ film: MotionFilm; asset: MotionAsset; assets: MotionAsset[] }>(
      `/api/motion/${id}/resources/import`,
      { method: "POST", body: JSON.stringify(body) },
    ),
  importMotionAssetUrl: (id: string, body: { url: string; name?: string }) =>
    request<{ film: MotionFilm; asset: MotionAsset; assets: MotionAsset[] }>(
      `/api/motion/${id}/assets/from-url`,
      { method: "POST", body: JSON.stringify(body) },
    ),
  autoMotionResources: (id: string, instruction = "") =>
    request<{
      film: MotionFilm;
      requests: {
        provider: string;
        kind: string;
        query: string;
        name: string;
        count: number;
        color: string;
      }[];
      assets: MotionAsset[];
      assets_all: MotionAsset[];
      errors: string[];
    }>(`/api/motion/${id}/resources/auto`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),
  motionCredits: (id: string) => requestText(`/api/motion/${id}/credits`),
  updateMotionProviders: (body: {
    flaticon_api_key?: string | null;
    clear_flaticon_api_key?: boolean;
  }) =>
    request<{ motion: { providers: MotionProviderInfo[] } }>(
      "/api/settings/motion-providers",
      { method: "PUT", body: JSON.stringify(body) },
    ),
  clearMotionProviders: () =>
    request<{ motion: { providers: MotionProviderInfo[] } }>(
      "/api/settings/motion-providers",
      { method: "DELETE" },
    ),
  brandKits: () => request<{ kits: BrandKit[] }>("/api/brand-kits"),
  createBrandKit: (body: {
    name: string;
    brand: BrandContext;
    palette?: Partial<MotionPalette> | null;
    font?: string;
    logo_from_motion_id?: string;
  }) =>
    request<{ kit: BrandKit }>("/api/brand-kits", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  patchBrandKit: (
    id: string,
    body: Partial<{ name: string; brand: BrandContext; palette: Partial<MotionPalette>; font: string }>,
  ) =>
    request<{ kit: BrandKit }>(`/api/brand-kits/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteBrandKit: (id: string) =>
    request<{ ok: boolean }>(`/api/brand-kits/${id}`, { method: "DELETE" }),
  uploadBrandKitLogo: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ kit: BrandKit }>(`/api/brand-kits/${id}/logo`, {
      method: "POST",
      body: form,
    });
  },
  deleteBrandKitLogo: (id: string) =>
    request<{ kit: BrandKit }>(`/api/brand-kits/${id}/logo`, { method: "DELETE" }),
  applyBrandKit: (motionId: string, kitId: string) =>
    request<{ film: MotionFilm; kit: BrandKit }>(
      `/api/motion/${motionId}/brand-kit`,
      { method: "POST", body: JSON.stringify({ kit_id: kitId }) },
    ),
  lyrics: () => request<{ lyrics: LyricVideo[] }>("/api/lyrics"),
  lyric: (id: string) => request<LyricPayload>(`/api/lyrics/${id}`),
  createLyric: (form: FormData) =>
    request<LyricPayload>("/api/lyrics", { method: "POST", body: form }),
  patchLyric: (id: string, body: LyricPatchBody) =>
    request<LyricPayload>(`/api/lyrics/${id}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  renderLyric: (id: string) =>
    request<LyricPayload>(`/api/lyrics/${id}/render`, { method: "POST" }),
  transcribeLyric: (id: string) =>
    request<LyricPayload>(`/api/lyrics/${id}/transcribe`, { method: "POST" }),
  lyricWaveform: (id: string, points = 320) =>
    request<{ peaks: number[]; duration: number }>(
      `/api/lyrics/${id}/waveform?points=${points}`,
    ),
  deleteLyric: (id: string) =>
    request<{ ok: boolean }>(`/api/lyrics/${id}`, { method: "DELETE" }),
};
