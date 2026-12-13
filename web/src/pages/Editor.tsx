import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Download,
  Loader2,
  Palette,
  Play,
  Save,
  Trash2,
  Wand2,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { CategoryBadge } from "../components/CategoryBadge";
import { ErrorBox, PageHeader } from "../components/PageHeader";
import { PublishPanel } from "../components/PublishPanel";
import { ScoreRing } from "../components/ScoreRing";
import { StatusPill } from "../components/StatusPill";
import { SubtitleEditor } from "../components/SubtitleEditor";
import { SubtitlePreview } from "../components/SubtitlePreview";
import { TrimBar } from "../components/TrimBar";
import { Button, buttonVariants } from "../components/ui/button";
import { Dialog } from "../components/ui/dialog";
import { Field, Input } from "../components/ui/input";
import { Progress, Skeleton } from "../components/ui/progress";
import { Segmented } from "../components/ui/segmented";
import { Select } from "../components/ui/select";
import { Stepper } from "../components/ui/stepper";
import { Switch } from "../components/ui/switch";
import { useI18n } from "../i18n";
import {
  api,
  type AppSettings,
  type Clip,
  type ClipPayload,
  type SubtitlePreset,
} from "../lib/api";
import { cn } from "../lib/cn";
import { clock, duration, relativeDate } from "../lib/format";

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

const STEP_IDS = ["montage", "subtitles", "overlay", "render", "publish"] as const;

type StepId = (typeof STEP_IDS)[number];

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
  description: "",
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

function StepPanel({
  id,
  active,
  children,
}: {
  id: StepId;
  active: boolean;
  children: ReactNode;
}) {
  return (
    <div
      role="tabpanel"
      id={`step-panel-${id}`}
      aria-labelledby={`step-tab-${id}`}
      hidden={!active}
      className={active ? "animate-step space-y-5" : "space-y-5"}
    >
      {children}
    </div>
  );
}

function StepHeader({ title, hint }: { title: string; hint: string }) {
  return (
    <div>
      <h2 className="font-display text-[24px] leading-none">{title}</h2>
      <p className="mt-2 text-[11px] leading-relaxed text-dim">{hint}</p>
    </div>
  );
}

export default function Editor() {
  const { t } = useI18n();
  const { projectId = "", clipId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const videoRef = useRef<HTMLVideoElement>(null);
  const stepBodyRef = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<{ clipId: string; draft: Draft } | null>(null);
  const [step, setStep] = useState<StepId>("montage");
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

  useEffect(() => {
    stepBodyRef.current?.scrollTo({ top: 0 });
  }, [step]);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["clip", clipId] });
    void queryClient.invalidateQueries({ queryKey: ["clip-subtitles", clipId] });
    void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
  };

  const save = useMutation({
    mutationFn: (draft: Draft) => {
      if (!settings.data) throw new Error(t("editor.error.settings"));
      return api.patchClip(clipId, payload(draft, settings.data));
    },
    onSuccess: () => {
      setSaved(true);
      invalidate();
    },
  });

  const render = useMutation({
    mutationFn: async (draft: Draft) => {
      if (!settings.data) throw new Error(t("editor.error.settings"));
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
    return <ErrorBox message={(query.error as Error)?.message ?? t("editor.error.notFound")} />;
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
  const stepIndex = STEP_IDS.findIndex((item) => item === step);
  const goTo = (position: number) =>
    setStep(STEP_IDS[Math.max(0, Math.min(STEP_IDS.length - 1, position))]);
  const stepLabel = (id: StepId) => t(`editor.steps.${id}`);
  const presetLabel = (item: SubtitlePreset) => {
    const key = `preset.${item.id}.label`;
    const value = t(key);
    return value === key ? item.label : value;
  };
  const presetDescription = (item: SubtitlePreset) => {
    const key = `preset.${item.id}.description`;
    const value = t(key);
    return value === key ? item.description : value;
  };
  const reframeOptions = (settings.data.reframes ?? ["auto", "center", "blur"]).map((value) => ({
    value,
    label: t(`editor.reframe.${value}`),
  }));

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
          eyebrow={t("editor.eyebrow")}
          title={draft.title || t("editor.untitled")}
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
                  <Download size={13} /> {t("editor.download")}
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

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(390px,1fr)] lg:items-start">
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
                        {activeJob?.stage || t("editor.renderStage")}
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
                <Play size={13} /> {t("editor.play")}
              </Button>
              <span className="mono-num text-[10.5px] text-dim">
                {ready
                  ? t("editor.player.ready")
                  : t("editor.player.sourceLimited", {
                      start: clock(draft.start),
                      end: clock(draft.end),
                    })}
              </span>
            </div>
          </div>

          <div className="panel p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="eyebrow">{t("editor.subtitles.title")}</p>
                <p className="mt-1 text-[11px] text-dim">{t("editor.subtitles.hint")}</p>
              </div>
              <span className="mono-num text-[11px] text-dim">{subtitles.length}</span>
            </div>
            <div className="mt-4 max-h-44 space-y-1.5 overflow-y-auto pr-2">
              {subtitles.length === 0 ? (
                <p className="text-[11px] text-dim">{t("editor.subtitles.empty")}</p>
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

        <aside>
          <div className="panel flex flex-col overflow-hidden lg:h-[calc(100dvh-3rem)] lg:min-h-[520px]">
            <div className="border-b border-line-soft px-4 pb-3.5 pt-4">
              <div className="flex items-center justify-between gap-3">
                <p className="eyebrow">{t("editor.settings")}</p>
                <div className="flex items-center gap-0.5">
                  <button
                    type="button"
                    onClick={() => goTo(stepIndex - 1)}
                    disabled={stepIndex === 0}
                    aria-label={t("editor.stepPrev")}
                    className="grid h-6 w-6 place-items-center rounded-full text-dim transition-colors hover:text-text disabled:opacity-30 disabled:hover:text-dim"
                  >
                    <ChevronLeft size={13} />
                  </button>
                  <span className="mono-num px-1 text-[9.5px] text-dim">
                    {String(stepIndex + 1).padStart(2, "0")} /{" "}
                    {String(STEP_IDS.length).padStart(2, "0")}
                  </span>
                  <button
                    type="button"
                    onClick={() => goTo(stepIndex + 1)}
                    disabled={stepIndex === STEP_IDS.length - 1}
                    aria-label={t("editor.stepNext")}
                    className="grid h-6 w-6 place-items-center rounded-full text-dim transition-colors hover:text-text disabled:opacity-30 disabled:hover:text-dim"
                  >
                    <ChevronRight size={13} />
                  </button>
                </div>
              </div>
              <Stepper
                className="mt-3"
                steps={STEP_IDS.map((id) => ({
                  id,
                  label: stepLabel(id),
                  badge:
                    id === "render" ? (
                      rendering ? (
                        <span className="animate-pulse-soft h-1.5 w-1.5 rounded-full bg-amber" />
                      ) : ready ? (
                        <span className="h-1.5 w-1.5 rounded-full bg-mint" />
                      ) : undefined
                    ) : undefined,
                }))}
                value={step}
                onChange={(id) => setStep(id as StepId)}
                label={t("editor.stepsLabel")}
              />
            </div>

            <div
              ref={stepBodyRef}
              className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4 [scrollbar-gutter:stable]"
            >
              <StepPanel id="montage" active={step === "montage"}>
                <StepHeader
                  title={t("editor.montage.title")}
                  hint={t("editor.montage.hint")}
                />

                <div>
                  <div className="flex items-center justify-between gap-3">
                    <span className="text-[12.5px] font-medium text-text/90">
                      {t("editor.cutPoints")}
                    </span>
                    <span className="mono-num text-[10px] text-dim">
                      {t("editor.maxDuration", {
                        n: settings.data.clip_max_s.toFixed(0),
                      })}
                    </span>
                  </div>
                  <div className="mt-3">
                    <TrimBar
                      total={project.duration}
                      start={draft.start}
                      end={draft.end}
                      maxDuration={settings.data.clip_max_s}
                      onChange={(start, end) => update({ start, end })}
                    />
                  </div>
                  {tooShort || tooLong ? (
                    <p className="mt-2 text-[11px] leading-relaxed text-coral">
                      {tooShort
                        ? t("editor.tooShort")
                        : t("editor.tooLong", {
                            n: settings.data.clip_max_s.toFixed(0),
                          })}
                    </p>
                  ) : null}
                </div>

                <Field label={t("editor.clipTitle")}>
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
                  <span className="text-[12.5px] font-medium text-text/90">
                    {t("editor.format")}
                  </span>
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
                  <span className="text-[12.5px] font-medium text-text/90">
                    {t("editor.reframe.label")}
                  </span>
                  <Select
                    value={draft.reframe}
                    onValueChange={(value) => update({ reframe: value })}
                    options={reframeOptions}
                    ariaLabel={t("editor.reframe.label")}
                  />
                </div>

                {moment ? (
                  <div className="rounded-xl border border-line-soft bg-ink/40 p-3.5">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="eyebrow">{t("editor.sourceMoment")}</p>
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          <CategoryBadge category={moment.category} />
                          <span className="mono-num text-[9.5px] text-dim">
                            {moment.start_clock} – {moment.end_clock}
                          </span>
                        </div>
                      </div>
                      <ScoreRing score={moment.score} size={38} stroke={3} />
                    </div>
                    <p className="mt-3 line-clamp-5 text-[12px] leading-relaxed text-muted">
                      {t("quote.open")}
              {moment.quote}
              {t("quote.close")}
                    </p>
                    {moment.justification ? (
                      <p className="mt-2 line-clamp-3 text-[10.5px] leading-relaxed text-dim">
                        {moment.justification}
                      </p>
                    ) : null}
                  </div>
                ) : null}
              </StepPanel>

              <StepPanel id="subtitles" active={step === "subtitles"}>
                <StepHeader
                  title={t("editor.subtitlesStep.title")}
                  hint={t("editor.subtitlesStep.hint")}
                />

                <SubtitlePreview
                  className="h-40 w-full"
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

                <div className="grid grid-cols-3 gap-1.5">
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
                          {presetLabel(item)}
                        </span>
                        <span className="mt-0.5 block truncate text-[9px] text-dim">
                          {presetDescription(item)}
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

                <div className="space-y-3.5">
                  <div className="space-y-2">
                    <span className="text-[12.5px] font-medium text-text/90">
                      {t("editor.animation.label")}
                    </span>
                    <Segmented
                      value={draft.animation}
                      onChange={(value) => update({ animation: value })}
                      columns={3}
                      options={(settings.data.subtitle_animations ?? []).map((value) => ({
                        value,
                        label: t(`editor.animation.${value}`),
                      }))}
                    />
                  </div>

                  <div className="space-y-2">
                    <span className="text-[12.5px] font-medium text-text/90">
                      {t("editor.highlight.label")}
                    </span>
                    <Segmented
                      value={draft.highlight}
                      onChange={(value) => update({ highlight: value })}
                      columns={2}
                      options={(settings.data.subtitle_highlights ?? []).map((value) => ({
                        value,
                        label: t(`editor.highlight.${value}`),
                      }))}
                    />
                  </div>

                  <div className="space-y-2">
                    <span className="text-[12.5px] font-medium text-text/90">
                      {t("editor.position.label")}
                    </span>
                    <Segmented
                      value={draft.position}
                      onChange={(value) => update({ position: value })}
                      columns={3}
                      options={(settings.data.subtitle_positions ?? []).map((value) => ({
                        value,
                        label: t(`editor.position.${value}`),
                      }))}
                    />
                  </div>

                  <div className="space-y-2">
                    <span className="text-[12.5px] font-medium text-text/90">
                      {t("editor.wordsPerLine")}
                    </span>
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
                    <span className="text-[12.5px] font-medium text-text/90">
                      {t("editor.size.label")}
                    </span>
                    <Segmented
                      value={draft.sizeTier}
                      onChange={(value) => update({ sizeTier: value as SizeTier })}
                      columns={3}
                      options={[
                        { value: "compact", label: t("editor.size.compact") },
                        { value: "standard", label: t("editor.size.standard") },
                        { value: "large", label: t("editor.size.large") },
                      ]}
                    />
                  </div>

                  <div className="space-y-2">
                    <span className="text-[12.5px] font-medium text-text/90">
                      {t("editor.accent.label")}
                    </span>
                    <div className="flex flex-wrap items-center gap-2">
                      {ACCENTS.map((color) => (
                        <button
                          key={color}
                          type="button"
                          onClick={() => update({ accent: color })}
                          aria-label={t("editor.accent.colorAria", { color })}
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
                        {t("editor.accent.custom")}
                        <input
                          type="color"
                          value={draft.accent}
                          onChange={(event) => update({ accent: event.target.value })}
                          className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
                          aria-label={t("editor.accent.customAria")}
                        />
                      </label>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 items-center gap-x-3 gap-y-2 border-t border-line-soft pt-3.5">
                    <Switch
                      checked={draft.uppercase}
                      onCheckedChange={(checked) => update({ uppercase: checked })}
                      label={t("editor.uppercase")}
                    />
                    <Switch
                      checked={draft.emphasis}
                      onCheckedChange={(checked) => update({ emphasis: checked })}
                      label={t("editor.emphasis")}
                    />
                  </div>
                  <p className="text-[10px] leading-relaxed text-dim">
                    {t("editor.emphasisHint")}
                  </p>
                </div>

                <SubtitleEditor clipId={clipId} disabled={rendering} />
              </StepPanel>

              <StepPanel id="overlay" active={step === "overlay"}>
                <StepHeader
                  title={t("editor.overlay.title")}
                  hint={t("editor.overlay.hint")}
                />

                <div className="relative h-28 overflow-hidden rounded-xl border border-line bg-ink">
                  <div
                    aria-hidden
                    className="absolute inset-0"
                    style={{
                      background:
                        "radial-gradient(120% 90% at 50% 30%, #2a2a36 0%, #14141a 50%, #08080a 100%)",
                    }}
                  />
                  <span className="absolute left-2.5 top-2 rounded-full border border-white/10 bg-black/35 px-2 py-0.5 text-[8.5px] font-semibold uppercase tracking-[0.16em] text-white/55 backdrop-blur">
                    {t("editor.overlay.preview")}
                  </span>
                  {draft.hook ? (
                    <span
                      className={cn(
                        "absolute inset-x-5 truncate rounded-md bg-black/45 px-2 py-1 text-center text-[10px] font-bold uppercase tracking-wide text-white/90",
                        draft.position === "top" ? "bottom-4" : "top-9",
                      )}
                    >
                      {draft.hook}
                    </span>
                  ) : (
                    <span className="absolute inset-x-5 top-9 text-center text-[10px] text-white/25">
                      {t("editor.overlay.hookEmpty")}
                    </span>
                  )}
                  {draft.watermark ? (
                    <span className="absolute bottom-3 right-3 text-[9px] font-medium text-white/55">
                      {draft.watermark}
                    </span>
                  ) : null}
                  {draft.progressBar ? (
                    <span
                      className="absolute inset-x-0 bottom-0 h-1 opacity-80"
                      style={{ background: draft.accent }}
                    />
                  ) : null}
                </div>
                <p className="-mt-1 text-[10px] leading-relaxed text-dim">
                  {t("editor.overlay.note")}
                </p>

                <Field label={t("editor.overlay.hookField")} hint={t("editor.overlay.hookHint")}>
                  <Input
                    value={draft.hook}
                    placeholder={draft.title}
                    onChange={(event) => update({ hook: event.target.value })}
                  />
                </Field>

                <Field label={t("editor.overlay.watermark")} hint={t("common.optional")}>
                  <Input
                    value={draft.watermark}
                    placeholder={t("editor.overlay.watermarkPlaceholder")}
                    onChange={(event) => update({ watermark: event.target.value })}
                  />
                </Field>

                <Switch
                  checked={draft.progressBar}
                  onCheckedChange={(checked) => update({ progressBar: checked })}
                  label={t("editor.overlay.progressBar")}
                />
              </StepPanel>

              <StepPanel id="render" active={step === "render"}>
                <StepHeader
                  title={t("editor.render.title")}
                  hint={t("editor.render.hint")}
                />

                <div className="rounded-xl border border-line-soft bg-ink/40 p-3.5">
                  <div className="flex items-center justify-between gap-2">
                    <StatusPill status={clip.status} />
                    <span className="mono-num text-[9.5px] text-dim">
                      {clip.aspect} · {duration(draft.end - draft.start)}
                    </span>
                  </div>

                  {rendering ? (
                    <div className="mt-3 space-y-2">
                      <Progress value={activeJob?.progress ?? 0.08} />
                      <p className="text-[10.5px] leading-relaxed text-dim">
                        {activeJob?.message ||
                          activeJob?.stage ||
                          t("editor.render.preparing")}
                      </p>
                    </div>
                  ) : ready ? (
                    <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
                      {t("editor.render.done", { date: relativeDate(clip.rendered_at) })}
                    </p>
                  ) : (
                    <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
                      {t("editor.render.none")}
                    </p>
                  )}
                </div>

                {clip.error ? <ErrorBox message={clip.error} /> : null}

                {ready ? (
                  <a
                    href={clip.output_url}
                    download
                    className={cn(buttonVariants({ variant: "secondary" }), "w-full")}
                  >
                    <Download size={14} /> {t("editor.render.download")}
                  </a>
                ) : null}

                <p className="text-[10px] leading-relaxed text-dim">{t("editor.render.note")}</p>
              </StepPanel>

              <StepPanel id="publish" active={step === "publish"}>
                <StepHeader
                  title={t("editor.publish.title")}
                  hint={t("editor.publish.hint")}
                />

                {ready ? (
                  <PublishPanel clip={clip} embedded />
                ) : (
                  <div className="rounded-xl border border-dashed border-line bg-ink/30 p-5 text-center">
                    <p className="text-[12px] text-muted">{t("editor.publish.notReady")}</p>
                    <p className="mt-1 text-[10.5px] leading-relaxed text-dim">
                      {t("editor.publish.notReadyHint")}
                    </p>
                  </div>
                )}
              </StepPanel>
            </div>

            <div className="border-t border-line-soft px-4 py-3.5">
              {tooShort || tooLong ? (
                <p className="mb-2 text-[10.5px] leading-relaxed text-coral">
                  {tooShort
                    ? t("editor.tooShort")
                    : t("editor.tooLongFooter", {
                        duration: duration(settings.data.clip_max_s),
                      })}
                </p>
              ) : null}
              <div className="flex items-center gap-2">
                <Button
                  variant="primary"
                  className="flex-1"
                  onClick={() => render.mutate(draft)}
                  disabled={render.isPending || rendering || tooShort || tooLong}
                >
                  {render.isPending || rendering ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <Wand2 size={14} />
                  )}
                  {rendering
                    ? t("editor.render.busy")
                    : ready
                      ? t("editor.render.again")
                      : t("editor.render.submit")}
                </Button>
                <Button
                  variant="secondary"
                  className="w-11 px-0"
                  onClick={() => save.mutate(draft)}
                  disabled={save.isPending || !dirty}
                  aria-label={t("editor.render.saveAria")}
                  title={t("editor.render.saveAria")}
                >
                  {save.isPending ? (
                    <Loader2 size={14} className="animate-spin" />
                  ) : (
                    <Save size={14} />
                  )}
                </Button>
              </div>
              <p
                className={cn(
                  "mt-2.5 flex items-center gap-1.5 text-[10px]",
                  dirty ? "text-amber" : saved ? "text-mint" : "text-dim",
                )}
              >
                <span
                  className={cn(
                    "h-1 w-1 rounded-full",
                    dirty ? "bg-amber" : saved ? "bg-mint" : "bg-dim",
                  )}
                />
                {dirty
                  ? t("editor.status.dirty")
                  : saved
                    ? t("editor.status.saved")
                    : t("editor.status.clean")}
              </p>
            </div>
          </div>
        </aside>
      </div>

      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t("editor.delete.title")}
        description={t("editor.delete.body")}
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
            {t("common.cancel")}
          </Button>
          <Button variant="danger" onClick={() => remove.mutate()} disabled={remove.isPending}>
            {remove.isPending ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
            {t("common.delete")}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
