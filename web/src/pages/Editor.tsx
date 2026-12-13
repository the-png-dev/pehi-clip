import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Download,
  Loader2,
  Palette,
  Play,
  Save,
  Trash2,
  Wand2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { CategoryBadge } from "../components/CategoryBadge";
import { ErrorBox, PageHeader } from "../components/PageHeader";
import { ScoreRing } from "../components/ScoreRing";
import { StatusPill } from "../components/StatusPill";
import { SubtitlePreview } from "../components/SubtitlePreview";
import { TrimBar } from "../components/TrimBar";
import { Button, buttonVariants } from "../components/ui/button";
import { Dialog } from "../components/ui/dialog";
import { Field, Input } from "../components/ui/input";
import { Progress, Skeleton } from "../components/ui/progress";
import { Segmented } from "../components/ui/segmented";
import { Select } from "../components/ui/select";
import { Switch } from "../components/ui/switch";
import {
  api,
  type AppSettings,
  type Clip,
  type ClipPayload,
  type SubtitlePreset,
} from "../lib/api";
import { cn } from "../lib/cn";
import { clock, duration } from "../lib/format";

interface Draft {
  title: string;
  start: number;
  end: number;
  aspect: string;
  reframe: string;
  preset: string;
  animation: string;
  highlight: string;
  position: string;
  accent: string;
  sizeTier: SizeTier;
  maxWords: number;
  uppercase: boolean;
  emphasis: boolean;
  hook: string;
  watermark: string;
  progressBar: boolean;
}

const ANIMATIONS: Record<string, string> = {
  none: "Fixe",
  pop: "Pop",
  bounce: "Rebond",
  zoom: "Zoom",
  shake: "Shake",
  karaoke: "Karaoké",
};

const HIGHLIGHTS: Record<string, string> = {
  color: "Couleur",
  halo: "Halo",
  underline: "Souligné",
  none: "Aucun",
};

const POSITIONS: Record<string, string> = {
  bottom: "Bas",
  middle: "Milieu",
  top: "Haut",
};

const SIZE_FACTORS = { compact: 0.88, standard: 1, large: 1.14 } as const;
type SizeTier = keyof typeof SIZE_FACTORS;

const ACCENTS = [
  "#FFC24B",
  "#FFE24B",
  "#7BE0C1",
  "#5EC8FF",
  "#38F2FF",
  "#FF6B4A",
  "#FF5DA2",
  "#C7F464",
  "#B892FF",
  "#FFFFFF",
];

const FALLBACK_PRESET: SubtitlePreset = {
  id: "impact",
  label: "Impact",
  description: "Capitales, mot actif ambre",
  animation: "pop",
  highlight: "color",
  position: "bottom",
  uppercase: true,
  bold: true,
  max_words: 3,
  max_chars: 20,
  size: 74,
  emphasis: false,
  colors: { primary: "#FFFFFF", active: "#FFC24B", outline: "#08080A", halo: "#FFC24B" },
  palette: [],
};

const REFRAMES: Record<string, string> = {
  auto: "Auto — suit le visage",
  center: "Centré — crop fixe",
  blur: "Fond flou — image entière",
};

function presetFor(settings: AppSettings, id: string): SubtitlePreset {
  const list = settings.subtitle_presets_detail ?? [];
  return (
    list.find((item) => item.id === id) ??
    list.find((item) => item.id === "impact") ??
    list[0] ??
    FALLBACK_PRESET
  );
}

function nearestSizeTier(ratio: number): SizeTier {
  const entries = Object.entries(SIZE_FACTORS) as [SizeTier, number][];
  return entries.reduce((best, entry) =>
    Math.abs(entry[1] - ratio) < Math.abs(best[1] - ratio) ? entry : best,
  )[0];
}

function sizeFor(settings: AppSettings, draft: Draft): number {
  return Math.round(presetFor(settings, draft.preset).size * SIZE_FACTORS[draft.sizeTier]);
}

function haloFor(preset: SubtitlePreset, accent: string): string {
  return preset.colors.halo.toLowerCase() === preset.colors.active.toLowerCase()
    ? accent
    : preset.colors.halo;
}

function fromClip(clip: Clip, settings: AppSettings): Draft {
  const preset = presetFor(settings, clip.style.subtitle_preset ?? "impact");
  const overrides = clip.style.subtitle_style ?? {};
  const size = Number(overrides.size ?? preset.size);
  return {
    title: clip.title,
    start: clip.start_time,
    end: clip.end_time,
    aspect: clip.aspect,
    reframe: clip.reframe,
    preset: preset.id,
    animation: String(overrides.animation ?? preset.animation),
    highlight: String(overrides.highlight ?? preset.highlight),
    position: String(overrides.position ?? preset.position),
    accent: String(overrides.active ?? preset.colors.active),
    sizeTier: nearestSizeTier(size / Math.max(1, preset.size)),
    maxWords: Number(overrides.max_words ?? preset.max_words),
    uppercase: Boolean(overrides.uppercase ?? preset.uppercase),
    emphasis: Boolean(overrides.emphasis ?? preset.emphasis),
    hook: clip.style.hook ?? clip.title,
    watermark: clip.style.watermark ?? "",
    progressBar: clip.style.progress_bar ?? true,
  };
}

function payload(draft: Draft, settings: AppSettings) {
  const preset = presetFor(settings, draft.preset);
  const halo = haloFor(preset, draft.accent);
  return {
    title: draft.title,
    start_time: draft.start,
    end_time: draft.end,
    aspect: draft.aspect,
    reframe: draft.reframe,
    style: {
      subtitle_preset: draft.preset,
      hook: draft.hook,
      watermark: draft.watermark,
      progress_bar: draft.progressBar,
      subtitle_style: {
        animation: draft.animation,
        highlight: draft.highlight,
        position: draft.position,
        active: draft.accent,
        halo,
        size: sizeFor(settings, draft),
        max_words: draft.maxWords,
        max_chars: Math.max(
          8,
          Math.min(
            60,
            Math.round(
              (preset.max_chars ?? 20) *
                (draft.maxWords / Math.max(1, preset.max_words)),
            ),
          ),
        ),
        uppercase: draft.uppercase,
        emphasis: draft.emphasis,
      },
    },
  };
}

export default function Editor() {
  const { projectId = "", clipId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const videoRef = useRef<HTMLVideoElement>(null);
  const [state, setState] = useState<{ clipId: string; draft: Draft } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [saved, setSaved] = useState(false);

  const query = useQuery({
    queryKey: ["clip", clipId],
    queryFn: () => api.clip(clipId),
    enabled: Boolean(clipId),
    refetchInterval: (current) => {
      const data = current.state.data as ClipPayload | undefined;
      return data && (data.clip.status === "queued" || data.clip.status === "rendering")
        ? 1200
        : false;
    },
  });

  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });

  useEffect(() => {
    if (query.data && settings.data && state?.clipId !== clipId) {
      setState({ clipId, draft: fromClip(query.data.clip, settings.data) });
      setSaved(false);
    }
  }, [query.data, settings.data, clipId, state?.clipId]);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["clip", clipId] });
    void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
  };

  const save = useMutation({
    mutationFn: (draft: Draft) => {
      if (!settings.data) throw new Error("réglages non chargés");
      return api.patchClip(clipId, payload(draft, settings.data));
    },
    onSuccess: () => {
      setSaved(true);
      invalidate();
    },
  });

  const render = useMutation({
    mutationFn: async (draft: Draft) => {
      if (!settings.data) throw new Error("réglages non chargés");
      await api.patchClip(clipId, payload(draft, settings.data));
      return api.renderClip(clipId);
    },
    onSuccess: () => {
      setSaved(false);
      invalidate();
    },
  });

  const remove = useMutation({
    mutationFn: () => api.deleteClip(clipId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/p/${projectId}`);
    },
  });

  if (query.isPending || !settings.data) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-10 w-52" />
        <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
          <Skeleton className="aspect-video w-full" />
          <Skeleton className="h-96 w-full" />
        </div>
      </div>
    );
  }

  if (query.isError || !query.data) {
    return <ErrorBox message={(query.error as Error)?.message ?? "Clip introuvable"} />;
  }

  const data = query.data;
  const { clip, project, subtitles } = data;
  const draft = state?.draft ?? fromClip(clip, settings.data);
  const preset = presetFor(settings.data, draft.preset);
  const update = (patch: Partial<Draft>) =>
    setState((previous) =>
      previous ? { ...previous, draft: { ...previous.draft, ...patch } } : previous,
    );

  const choosePreset = (id: string) => {
    const next = presetFor(settings.data, id);
    update({
      preset: next.id,
      animation: next.animation,
      highlight: next.highlight,
      position: next.position,
      accent: next.colors.active,
      sizeTier: "standard",
      maxWords: Number(next.max_words),
      uppercase: Boolean(next.uppercase),
      emphasis: Boolean(next.emphasis),
    });
  };

  const activeJob =
    data.job && data.job.clip_id === clipId && (data.job.status === "running" || data.job.status === "queued")
      ? data.job
      : null;
  const rendering = clip.status === "rendering" || clip.status === "queued";
  const ready = clip.status === "ready" && Boolean(clip.output_url);
  const tooShort = draft.end - draft.start < 1;
  const tooLong = draft.end - draft.start > (settings.data.clip_max_s ?? 90) + 5;
  const dirty =
    state !== null &&
    JSON.stringify(payload(draft, settings.data)) !==
      JSON.stringify(payload(fromClip(clip, settings.data), settings.data));
  const moment = data.moments.find((item) => item.id === clip.moment_id);

  const playSegment = () => {
    const video = videoRef.current;
    if (!video) return;
    video.currentTime = draft.start;
    void video.play();
  };

  return (
    <div className="space-y-6">
      <div>
        <Link
          to={`/p/${projectId}`}
          className="mb-5 inline-flex items-center gap-1.5 text-[11px] text-dim transition-colors hover:text-muted"
        >
          <ArrowLeft size={12} /> {project.title}
        </Link>
        <PageHeader
          eyebrow="Éditeur de clip"
          title={draft.title || "Clip sans titre"}
          subtitle={
            <span className="mono-num flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-dim">
              <span>
                {clock(draft.start)} → {clock(draft.end)}
              </span>
              <span>·</span>
              <span>{duration(draft.end - draft.start)}</span>
              <span>·</span>
              <span>{draft.aspect}</span>
              <span>·</span>
              <StatusPill status={clip.status} />
            </span>
          }
          actions={
            <>
              {ready ? (
                <a
                  href={clip.output_url}
                  download
                  className={buttonVariants({ variant: "secondary", size: "sm" })}
                >
                  <Download size={13} /> Télécharger
                </a>
              ) : null}
              <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(true)}>
                <Trash2 size={13} />
              </Button>
            </>
          }
        />
      </div>

      {render.isError || save.isError || remove.isError ? (
        <ErrorBox
          message={
            (render.error as Error | null)?.message ||
            (save.error as Error | null)?.message ||
            (remove.error as Error | null)?.message ||
            ""
          }
        />
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.45fr)_minmax(320px,0.9fr)]">
        <section className="space-y-4">
          <div className="panel overflow-hidden">
            <div className="relative flex justify-center bg-ink p-3">
              {ready ? (
                <video
                  key={clip.output_url}
                  src={clip.output_url}
                  poster={clip.poster_url || undefined}
                  controls
                  playsInline
                  className="max-h-[62vh] w-auto max-w-full rounded-lg ring-1 ring-white/10"
                />
              ) : (
                <>
                  <video
                    key={project.video_url}
                    ref={videoRef}
                    src={project.video_url}
                    poster={project.poster_url || undefined}
                    controls
                    playsInline
                    className="max-h-[62vh] w-auto max-w-full rounded-lg ring-1 ring-white/10"
                    onTimeUpdate={(event) => {
                      if (event.currentTarget.currentTime >= draft.end) {
                        event.currentTarget.pause();
                      }
                    }}
                  />
                  {rendering ? (
                    <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-ink/70 backdrop-blur-sm">
                      <Loader2 size={22} className="animate-spin text-amber" />
                      <p className="text-[12px] text-text">
                        {activeJob?.stage || "Rendu du clip"}
                      </p>
                      <div className="w-52">
                        <Progress value={activeJob?.progress ?? 0.1} />
                      </div>
                    </div>
                  ) : null}
                </>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-3 border-t border-line-soft px-4 py-3">
              <Button size="sm" variant="secondary" onClick={playSegment} disabled={ready}>
                <Play size={13} /> Lire l'extrait
              </Button>
              <span className="mono-num text-[10.5px] text-dim">
                {ready
                  ? "Aperçu du rendu MP4"
                  : `Source limitée à ${clock(draft.start)} – ${clock(draft.end)}`}
              </span>
              {dirty ? (
                <span className="ml-auto text-[10.5px] text-amber">Modifications non rendues</span>
              ) : saved ? (
                <span className="ml-auto text-[10.5px] text-mint">Réglages enregistrés</span>
              ) : null}
            </div>
          </div>

          <div className="panel p-5">
            <div className="flex items-center justify-between gap-3">
              <p className="eyebrow">Points de coupe</p>
              <span className="text-[10px] text-dim">
                max {settings.data.clip_max_s.toFixed(0)} s
              </span>
            </div>
            <p className="mt-1 text-[11px] text-dim">Ajuste le début et la fin, puis rends.</p>
            <div className="mt-4">
              <TrimBar
                total={project.duration}
                start={draft.start}
                end={draft.end}
                maxDuration={settings.data.clip_max_s}
                onChange={(start, end) => update({ start, end })}
              />
            </div>
            {tooShort || tooLong ? (
              <p className="mt-3 text-[11px] text-coral">
                {tooShort
                  ? "Le clip doit durer au moins une seconde."
                  : `Le clip dépasse la durée maximale de ${settings.data.clip_max_s.toFixed(0)} s.`}
              </p>
            ) : null}
          </div>

          <div className="panel p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="eyebrow">Sous-titres générés</p>
                <p className="mt-1 text-[11px] text-dim">
                  Mot par mot, brûlés au rendu. La correction manuelle viendra après le MVP.
                </p>
              </div>
              <span className="mono-num text-[11px] text-dim">{subtitles.length}</span>
            </div>
            <div className="mt-4 max-h-44 space-y-1.5 overflow-y-auto pr-2">
              {subtitles.length === 0 ? (
                <p className="text-[11px] text-dim">
                  Les sous-titres apparaîtront après le premier rendu.
                </p>
              ) : (
                subtitles.map((line, index) => (
                  <div
                    key={index}
                    className="grid grid-cols-[46px_1fr] gap-2 text-[11.5px] leading-relaxed"
                  >
                    <span className="mono-num text-[9.5px] text-dim">
                      {line.start_time.toFixed(1)}s
                    </span>
                    <span className="text-muted">{line.text}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </section>

        <aside className="space-y-4">
          <div className="panel p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="eyebrow">Sous-titres dynamiques</p>
                <p className="mt-1 text-[11px] leading-relaxed text-dim">
                  Le mot prononcé prend vie : pop, halo, karaoké. Le style est gravé au rendu.
                </p>
              </div>
              {moment ? <ScoreRing score={moment.score} size={46} stroke={3} /> : null}
            </div>

            <SubtitlePreview
              className="mt-4 h-44 w-full"
              animation={draft.animation}
              highlight={draft.highlight}
              position={draft.position}
              uppercase={draft.uppercase}
              size={sizeFor(settings.data, draft)}
              primary={preset.colors.primary}
              active={draft.accent}
              halo={haloFor(preset, draft.accent)}
              outline={preset.colors.outline}
              bold={preset.bold}
            />

            <div className="mt-4 grid grid-cols-3 gap-1.5">
              {(settings.data.subtitle_presets_detail ?? []).map((item) => {
                const selected = item.id === draft.preset;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => choosePreset(item.id)}
                    className={cn(
                      "rounded-lg border px-2 py-2 text-left transition-colors",
                      selected
                        ? "border-amber/50 bg-amber-soft"
                        : "border-line bg-ink/40 hover:border-[#3a3a44] hover:bg-raised/60",
                    )}
                    aria-pressed={selected}
                  >
                    <span className="block truncate text-[11px] font-medium text-text">
                      {item.label}
                    </span>
                    <span className="mt-0.5 block truncate text-[9px] text-dim">
                      {item.description}
                    </span>
                    <span className="mt-1.5 flex gap-1">
                      <i
                        className="h-1.5 w-4 rounded-full"
                        style={{ background: item.colors.primary }}
                      />
                      <i
                        className="h-1.5 w-4 rounded-full"
                        style={{ background: item.colors.active }}
                      />
                    </span>
                  </button>
                );
              })}
            </div>

            <div className="mt-5 space-y-3.5">
              <div className="space-y-2">
                <span className="text-[12.5px] font-medium text-text/90">Animation</span>
                <Segmented
                  value={draft.animation}
                  onChange={(value) => update({ animation: value })}
                  columns={3}
                  options={(settings.data.subtitle_animations ?? []).map((value) => ({
                    value,
                    label: ANIMATIONS[value] ?? value,
                  }))}
                />
              </div>

              <div className="space-y-2">
                <span className="text-[12.5px] font-medium text-text/90">Surlignage</span>
                <Segmented
                  value={draft.highlight}
                  onChange={(value) => update({ highlight: value })}
                  columns={2}
                  options={(settings.data.subtitle_highlights ?? []).map((value) => ({
                    value,
                    label: HIGHLIGHTS[value] ?? value,
                  }))}
                />
              </div>

              <div className="space-y-2">
                <span className="text-[12.5px] font-medium text-text/90">Position à l'écran</span>
                <Segmented
                  value={draft.position}
                  onChange={(value) => update({ position: value })}
                  columns={3}
                  options={(settings.data.subtitle_positions ?? []).map((value) => ({
                    value,
                    label: POSITIONS[value] ?? value,
                  }))}
                />
              </div>

              <div className="space-y-2">
                <span className="text-[12.5px] font-medium text-text/90">Mots par ligne</span>
                <Segmented
                  value={String(draft.maxWords)}
                  onChange={(value) => update({ maxWords: Number(value) })}
                  columns={4}
                  options={[2, 3, 4, 5].map((value) => ({
                    value: String(value),
                    label: String(value),
                  }))}
                />
              </div>

              <div className="space-y-2">
                <span className="text-[12.5px] font-medium text-text/90">Taille</span>
                <Segmented
                  value={draft.sizeTier}
                  onChange={(value) => update({ sizeTier: value as SizeTier })}
                  columns={3}
                  options={[
                    { value: "compact", label: "Compact" },
                    { value: "standard", label: "Standard" },
                    { value: "large", label: "Large" },
                  ]}
                />
              </div>

              <div className="space-y-2">
                <span className="text-[12.5px] font-medium text-text/90">Teinte d'accent</span>
                <div className="flex flex-wrap items-center gap-2">
                  {ACCENTS.map((color) => (
                    <button
                      key={color}
                      type="button"
                      onClick={() => update({ accent: color })}
                      aria-label={`Couleur ${color}`}
                      aria-pressed={draft.accent.toLowerCase() === color.toLowerCase()}
                      className={cn(
                        "h-6 w-6 rounded-full border transition-transform hover:scale-110",
                        draft.accent.toLowerCase() === color.toLowerCase()
                          ? "border-white/80 ring-2 ring-white/20"
                          : "border-white/10",
                      )}
                      style={{ background: color }}
                    />
                  ))}
                  <label className="relative ml-auto flex h-7 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-ink/50 px-2 text-[10px] text-dim transition-colors hover:text-muted">
                    <Palette size={12} />
                    Perso
                    <input
                      type="color"
                      value={draft.accent}
                      onChange={(event) => update({ accent: event.target.value })}
                      className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
                      aria-label="Couleur personnalisée"
                    />
                  </label>
                </div>
              </div>

              <div className="grid grid-cols-2 items-center gap-x-3 gap-y-2 border-t border-line-soft pt-3.5">
                <Switch
                  checked={draft.uppercase}
                  onCheckedChange={(checked) => update({ uppercase: checked })}
                  label="Majuscules"
                />
                <Switch
                  checked={draft.emphasis}
                  onCheckedChange={(checked) => update({ emphasis: checked })}
                  label="Mots forts"
                />
              </div>
              <p className="text-[10px] leading-relaxed text-dim">
                « Mots forts » agrandit les mots déjà insistants (capitales, nombres,
                ponctuation). Le karaoké ignore les couleurs alternées du preset.
              </p>
            </div>
          </div>

          <div className="panel p-5">
            <div>
              <p className="eyebrow">Montage</p>
              <p className="mt-1 text-[11px] text-dim">Appliqués au prochain rendu.</p>
            </div>

            <div className="mt-4 space-y-4">
              <Field label="Titre du clip">
                <Input
                  value={draft.title}
                  onChange={(event) => {
                    const title = event.target.value;
                    update(
                      draft.hook === draft.title ? { title, hook: title } : { title },
                    );
                  }}
                />
              </Field>

              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">Format</span>
                <Segmented
                  value={draft.aspect}
                  onChange={(value) => update({ aspect: value })}
                  options={[
                    { value: "9:16", label: "9:16" },
                    { value: "1:1", label: "1:1" },
                    { value: "16:9", label: "16:9" },
                    { value: "4:5", label: "4:5" },
                  ]}
                />
              </div>

              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">Cadrage</span>
                <Select
                  value={draft.reframe}
                  onValueChange={(value) => update({ reframe: value })}
                  options={Object.entries(REFRAMES).map(([value, label]) => ({ value, label }))}
                  ariaLabel="Mode de cadrage"
                />
              </div>
            </div>
          </div>

          <div className="panel p-5">
            <div>
              <p className="eyebrow">Habillage</p>
              <p className="mt-1 text-[11px] text-dim">
                Accroche, signature et repère de progression.
              </p>
            </div>

            <div className="mt-4 space-y-4">
              <Field label="Accroche affichée" hint="4 s en haut">
                <Input
                  value={draft.hook}
                  placeholder={draft.title}
                  onChange={(event) => update({ hook: event.target.value })}
                />
              </Field>

              <Field label="Watermark" hint="optionnel">
                <Input
                  value={draft.watermark}
                  placeholder="@toncompte"
                  onChange={(event) => update({ watermark: event.target.value })}
                />
              </Field>

              <Switch
                checked={draft.progressBar}
                onCheckedChange={(checked) => update({ progressBar: checked })}
                label="Barre de progression"
              />
            </div>
          </div>

          <div className="panel p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="eyebrow">Rendu</p>
                <p className="mt-1 text-[11px] text-dim">
                  H.264 + AAC · 1080p · faststart
                </p>
              </div>
              <StatusPill status={clip.status} />
            </div>

            {rendering ? (
              <div className="mt-4 space-y-2">
                <Progress value={activeJob?.progress ?? 0.08} />
                <p className="text-[11px] text-dim">
                  {activeJob?.message || activeJob?.stage || "Préparation du rendu…"}
                </p>
              </div>
            ) : null}

            {clip.error ? (
              <div className="mt-4">
                <ErrorBox message={clip.error} />
              </div>
            ) : null}

            <div className="mt-5 flex flex-col gap-2">
              <Button
                variant="primary"
                onClick={() => render.mutate(draft)}
                disabled={render.isPending || rendering || tooShort || tooLong}
              >
                {render.isPending || rendering ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <Wand2 size={14} />
                )}
                {rendering ? "Rendu en cours…" : ready ? "Rendre à nouveau" : "Rendre le clip"}
              </Button>
              <Button
                variant="secondary"
                onClick={() => save.mutate(draft)}
                disabled={save.isPending || !dirty}
              >
                {save.isPending ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
                Enregistrer les réglages
              </Button>
              {ready ? (
                <a
                  href={clip.output_url}
                  download
                  className={cn(buttonVariants({ variant: "ghost" }), "justify-center")}
                >
                  <Download size={14} /> Télécharger le MP4
                </a>
              ) : null}
            </div>
          </div>

          {moment ? (
            <div className="rounded-[18px] border border-line-soft bg-panel/50 p-5">
              <div className="flex items-center justify-between gap-2">
                <CategoryBadge category={moment.category} />
                <span className="mono-num text-[10px] text-dim">
                  {moment.start_clock} – {moment.end_clock}
                </span>
              </div>
              <p className="mt-3 text-[12px] leading-relaxed text-muted">« {moment.quote} »</p>
              {moment.justification ? (
                <p className="mt-2 text-[11px] leading-relaxed text-dim">
                  {moment.justification}
                </p>
              ) : null}
            </div>
          ) : null}
        </aside>
      </div>

      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="Supprimer ce clip ?"
        description="Le MP4, le poster et les sous-titres seront retirés. Le passage d'origine reste dans le projet."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
            Annuler
          </Button>
          <Button variant="danger" onClick={() => remove.mutate()} disabled={remove.isPending}>
            {remove.isPending ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
            Supprimer
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
