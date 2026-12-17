import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Loader2, Music2, Sparkles, X } from "lucide-react";
import { useRef, useState, type ChangeEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ErrorBox, PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui/button";
import { Field, Input, Textarea } from "../components/ui/input";
import { Segmented } from "../components/ui/segmented";
import { Select } from "../components/ui/select";
import { useI18n } from "../i18n";
import { api } from "../lib/api";
import { cn } from "../lib/cn";
import { fileSize } from "../lib/format";

export default function MotionNew() {
  const { t, locale } = useI18n();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const audioRef = useRef<HTMLInputElement>(null);

  const settingsQuery = useQuery({
    queryKey: ["settings"],
    queryFn: api.settings,
    staleTime: 60_000,
  });
  const projectsQuery = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  const kitsQuery = useQuery({ queryKey: ["brand-kits"], queryFn: api.brandKits });
  const settings = settingsQuery.data;
  const motion = settings?.motion;

  const [brief, setBrief] = useState("");
  const [title, setTitle] = useState("");
  const [context, setContext] = useState("");
  const [projectId, setProjectId] = useState("");
  const [brandKitId, setBrandKitId] = useState("");
  const [format, setFormat] = useState("16:9");
  const [duration, setDuration] = useState(18);
  const [fps, setFps] = useState(30);
  const [paletteId, setPaletteId] = useState("");
  const [mode, setMode] = useState<"cinetic" | "templates">("cinetic");
  const [audio, setAudio] = useState<File | null>(null);
  const [localError, setLocalError] = useState("");
  const [initialized, setInitialized] = useState(false);

  if (motion && !initialized) {
    setInitialized(true);
    setFormat(motion.defaults.format || "16:9");
    setDuration(Math.round(motion.defaults.duration_s || 18));
    setFps(motion.defaults.fps || 30);
  }

  const mutation = useMutation({
    mutationFn: async () => {
      const created = await api.createMotion({
        brief: brief.trim(),
        title: title.trim(),
        context: context.trim(),
        language: locale,
        format,
        duration_s: duration,
        fps,
        palette_id: paletteId,
        source_project_id: projectId,
        mode,
        brand_kit_id: brandKitId,
        auto_plan: true,
      });
      if (audio) {
        try {
          await api.uploadMotionAudio(created.film.id, audio);
        } catch {
          /* the film exists; the music can be added again from its page */
        }
      }
      return created;
    },
    onSuccess: ({ film }) => {
      void queryClient.invalidateQueries({ queryKey: ["motion-films"] });
      navigate(`/motion/${film.id}`);
    },
  });

  const submit = () => {
    setLocalError("");
    if (brief.trim().length < 20) {
      setLocalError(t("motion.new.briefError"));
      return;
    }
    if (brief.trim().length > 4000) return;
    mutation.mutate();
  };

  const minDuration = motion?.defaults.min_duration_s ?? 4;
  const maxDuration = motion?.defaults.max_duration_s ?? 60;
  const formats = motion?.formats ?? [
    { id: "16:9", width: 1920, height: 1080, label_key: "", label: "16:9" },
    { id: "9:16", width: 1080, height: 1920, label_key: "", label: "9:16" },
    { id: "1:1", width: 1080, height: 1080, label_key: "", label: "1:1" },
  ];
  const palettes = motion?.palettes ?? [];
  const selectedPalette =
    palettes.find((item) => item.id === paletteId) ??
    palettes.find((item) => item.id === "midnight") ??
    palettes[0];
  const formatInfo = formats.find((item) => item.id === format) ?? formats[0];
  const formatLabel = (item: (typeof formats)[number]) => {
    const key = `motion.format.${item.id}.label`;
    const value = t(key);
    return value === key ? item.label : value;
  };
  const paletteLabel = (item: (typeof palettes)[number]) => {
    const key = `motion.palette.${item.id}.label`;
    const value = t(key);
    return value === key ? item.label : value;
  };
  const sample =
    title.trim() ||
    brief
      .trim()
      .split(/\s+/)
      .slice(0, 5)
      .join(" ");
  const aspectClass =
    format === "9:16"
      ? "aspect-[9/16] max-h-[430px] w-auto mx-auto"
      : format === "1:1"
        ? "aspect-square max-w-[340px] mx-auto"
        : "aspect-video w-full";
  const projectOptions = [
    { value: "", label: t("motion.new.projectNone") },
    ...(projectsQuery.data?.projects ?? []).map((project) => ({
      value: project.id,
      label: project.title,
    })),
  ];
  const kitOptions = [
    { value: "", label: t("motion.new.kitNone") },
    ...(kitsQuery.data?.kits ?? []).map((kit) => ({
      value: kit.id,
      label: kit.name,
    })),
  ];
  const audioValue = (event: ChangeEvent<HTMLInputElement>) => {
    const candidate = event.target.files?.[0] ?? null;
    setAudio(candidate);
    event.target.value = "";
  };

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/motion"
          className="mb-5 inline-flex items-center gap-1.5 text-[11px] text-dim transition-colors hover:text-muted"
        >
          <ArrowLeft size={12} /> {t("motion.new.back")}
        </Link>
        <PageHeader
          eyebrow={t("motion.new.eyebrow")}
          title={
            <>
              {t("motion.new.titleA")}
              <em className="text-amber">{t("motion.new.titleEm")}</em>
              {t("motion.new.titleB")}
            </>
          }
          subtitle={t("motion.new.subtitle")}
        />
      </div>

      {settings && !settings.ai.configured ? (
        <div className="rounded-xl border border-amber/30 bg-amber/10 px-4 py-3 text-[12px] leading-relaxed text-amber">
          {t("motion.new.needAi")}
        </div>
      ) : null}

      {localError || mutation.isError ? (
        <ErrorBox
          message={localError || (mutation.error as Error | null)?.message || ""}
        />
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.3fr)_minmax(320px,0.7fr)] lg:items-start">
        <section className="panel space-y-6 p-6 sm:p-7">
          <Field
            label={t("motion.new.briefLabel")}
            hint={t("motion.new.briefHint", { count: brief.length })}
          >
            <Textarea
              value={brief}
              onChange={(event) => setBrief(event.target.value.slice(0, 4000))}
              placeholder={t("motion.new.briefPlaceholder")}
              className="min-h-36 text-[13.5px] leading-relaxed"
              maxLength={4000}
              autoFocus
            />
          </Field>

          <div className="grid gap-5 sm:grid-cols-2">
            <Field label={t("motion.new.titleLabel")}>
              <Input
                value={title}
                onChange={(event) => setTitle(event.target.value.slice(0, 120))}
                placeholder={t("motion.new.titlePlaceholder")}
                maxLength={120}
              />
            </Field>
            <Field label={t("motion.new.projectLabel")}>
              <Select
                value={projectId}
                onValueChange={setProjectId}
                options={projectOptions}
                ariaLabel={t("motion.new.projectLabel")}
              />
            </Field>
          </div>

          <Field
            label={t("motion.new.kitLabel")}
            hint={t("motion.new.kitHint")}
          >
            <Select
              value={brandKitId}
              onValueChange={setBrandKitId}
              options={kitOptions}
              ariaLabel={t("motion.new.kitLabel")}
            />
          </Field>

          <Field
            label={t("motion.new.contextLabel")}
            hint={t("motion.new.contextHint")}
          >
            <Textarea
              value={context}
              onChange={(event) => setContext(event.target.value.slice(0, 12000))}
              placeholder={t("motion.new.contextPlaceholder")}
              className="min-h-24 text-[12.5px]"
            />
          </Field>

          <div className="space-y-2">
            <span className="text-[13px] font-medium text-text/90">
              {t("motion.new.modeLabel")}
            </span>
            <Segmented
              value={mode}
              onChange={setMode}
              options={[
                {
                  value: "cinetic",
                  label: t("motion.mode.cinetic.label"),
                  hint: t("motion.mode.cinetic.hint"),
                },
                {
                  value: "templates",
                  label: t("motion.mode.templates.label"),
                  hint: t("motion.mode.templates.hint"),
                },
              ]}
            />
          </div>

          <div className="grid gap-5 sm:grid-cols-2">
            <div className="space-y-2">
              <span className="text-[13px] font-medium text-text/90">
                {t("motion.new.formatLabel")}
              </span>
              <Segmented
                value={format}
                onChange={setFormat}
                options={formats.map((item) => ({
                  value: item.id,
                  label: formatLabel(item).split(" · ")[0],
                  hint: item.id === "16:9" ? "1920×1080" : item.id === "9:16" ? "1080×1920" : "1080×1080",
                }))}
              />
            </div>
            <div className="space-y-2">
              <div className="flex items-baseline justify-between">
                <span className="text-[13px] font-medium text-text/90">
                  {t("motion.new.fpsLabel")}
                </span>
              </div>
              <Segmented
                value={String(fps)}
                onChange={(value) => setFps(Number(value))}
                options={(motion?.fps ?? [30, 60]).map((value) => ({
                  value: String(value),
                  label: t("motion.new.fpsHint", { n: value }),
                }))}
              />
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-baseline justify-between gap-4">
              <label
                htmlFor="motion-duration"
                className="text-[13px] font-medium text-text/90"
              >
                {t("motion.new.durationLabel")}
              </label>
              <span className="mono-num text-[12px] text-amber">
                {t("motion.new.durationValue", { n: duration })}
              </span>
            </div>
            <input
              id="motion-duration"
              type="range"
              min={minDuration}
              max={maxDuration}
              step={1}
              value={duration}
              onChange={(event) => setDuration(Number(event.target.value))}
              className="h-1.5 w-full cursor-pointer appearance-none rounded-full bg-raised accent-amber"
            />
            <div className="mono-num flex justify-between text-[9.5px] text-dim">
              <span>{minDuration} s</span>
              <span>{maxDuration} s</span>
            </div>
          </div>

          <div className="space-y-2">
            <span className="text-[13px] font-medium text-text/90">
              {t("motion.new.paletteLabel")}
            </span>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <button
                type="button"
                onClick={() => setPaletteId("")}
                aria-pressed={paletteId === ""}
                className={cn(
                  "flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-[11.5px] transition-colors",
                  paletteId === ""
                    ? "border-amber/50 bg-amber/10 text-text"
                    : "border-line bg-ink/40 text-muted hover:border-line hover:text-text",
                )}
              >
                <span className="grid h-5 w-5 place-items-center rounded-full border border-dashed border-dim text-[9px] text-dim">
                  ✦
                </span>
                {t("motion.new.paletteAuto")}
              </button>
              {palettes.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setPaletteId(item.id)}
                  aria-pressed={paletteId === item.id}
                  className={cn(
                    "flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-[11.5px] transition-colors",
                    paletteId === item.id
                      ? "border-amber/50 bg-amber/10 text-text"
                      : "border-line bg-ink/40 text-muted hover:border-line hover:text-text",
                  )}
                >
                  <span className="flex -space-x-1">
                    <span
                      className="h-4 w-4 rounded-full border border-white/15"
                      style={{ background: item.ground }}
                    />
                    <span
                      className="h-4 w-4 rounded-full border border-white/15"
                      style={{ background: item.ink }}
                    />
                    <span
                      className="h-4 w-4 rounded-full border border-white/15"
                      style={{ background: item.accent }}
                    />
                  </span>
                  <span className="truncate">{paletteLabel(item)}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-2">
            <p className="text-[13px] font-medium text-text/90">
              {t("motion.new.audioLabel")}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={audioRef}
                type="file"
                accept="audio/*,.mp3,.m4a,.wav,.aac,.ogg,.flac,.opus"
                className="sr-only"
                onChange={audioValue}
              />
              <Button
                variant="secondary"
                size="sm"
                onClick={() => audioRef.current?.click()}
              >
                <Music2 size={13} />
                {audio ? t("motion.film.audioReplace") : t("motion.new.audioChoose")}
              </Button>
              {audio ? (
                <>
                  <span className="max-w-[220px] truncate text-[11px] text-muted">
                    {audio.name} · {fileSize(audio.size)}
                  </span>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setAudio(null)}
                    aria-label={t("motion.new.audioRemove")}
                  >
                    <X size={13} />
                  </Button>
                </>
              ) : null}
            </div>
            <p className="text-[10.5px] text-dim">
              {t("motion.new.audioHint", { max: motion?.max_audio_mb ?? 25 })}
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-soft pt-5">
            <p className="max-w-md text-[10.5px] leading-relaxed text-dim">
              {t("motion.new.note")}
            </p>
            <Button
              variant="primary"
              size="lg"
              onClick={submit}
              disabled={mutation.isPending || brief.trim().length < 20}
            >
              {mutation.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Sparkles size={15} />
              )}
              {mutation.isPending
                ? t("motion.new.submitting")
                : t("motion.new.submit")}
            </Button>
          </div>
        </section>

        <aside className="lg:sticky lg:top-6">
          <div className="panel overflow-hidden">
            <div className="flex items-center justify-between border-b border-line-soft px-4 py-3">
              <p className="eyebrow">{t("motion.new.previewLabel")}</p>
              <span className="mono-num text-[10px] text-dim">
                {formatInfo?.id} · {fps} fps · {duration} s
              </span>
            </div>
            <div className="grid place-items-center bg-ink p-4">
              <div
                className={cn(
                  "relative flex w-full flex-col justify-center overflow-hidden rounded-lg p-6 ring-1 ring-white/10",
                  aspectClass,
                )}
                style={{ background: selectedPalette?.ground ?? "#0A0E1A" }}
              >
                <span
                  className="mb-4 block h-1 w-10 rounded-full"
                  style={{ background: selectedPalette?.accent ?? "#4C7DFF" }}
                />
                <p
                  className="text-left text-[clamp(18px,2.4vw,30px)] font-semibold leading-[1.08] tracking-[-0.02em]"
                  style={{ color: selectedPalette?.ink ?? "#F5F2EA" }}
                >
                  {sample || t("motion.new.previewSample")}
                </p>
                <span
                  className="absolute bottom-3 right-3 text-[9px] uppercase tracking-[0.18em] opacity-50"
                  style={{ color: selectedPalette?.ink ?? "#F5F2EA" }}
                >
                  speech → motion
                </span>
              </div>
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
}
