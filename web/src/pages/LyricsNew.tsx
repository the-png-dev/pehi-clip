import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Loader2, Music2, Sparkles, Upload, X } from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
} from "react";
import { Link, useNavigate } from "react-router-dom";

import { ErrorBox, PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui/button";
import { Field, Input } from "../components/ui/input";
import { Segmented } from "../components/ui/segmented";
import { Select } from "../components/ui/select";
import { useI18n } from "../i18n";
import { api, type LyricStyleInfo } from "../lib/api";
import { cn } from "../lib/cn";
import { fileSize } from "../lib/format";
import { FALLBACK_STYLES, LANGUAGES, languageLabel } from "../lib/lyrics";

export default function LyricsNew() {
  const { t, intl } = useI18n();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);

  const settingsQuery = useQuery({
    queryKey: ["settings"],
    queryFn: api.settings,
    staleTime: 60_000,
  });
  const lyricsSettings = settingsQuery.data?.lyrics;

  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [style, setStyle] = useState("viral");
  const [format, setFormat] = useState("9:16");
  const [fps, setFps] = useState(30);
  const [language, setLanguage] = useState("auto");
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState("");
  const [initialized, setInitialized] = useState(false);

  useEffect(() => {
    if (!lyricsSettings || initialized) return;
    setInitialized(true);
    setStyle(lyricsSettings.defaults.style || "viral");
    setFormat(lyricsSettings.defaults.format || "9:16");
    setFps(lyricsSettings.defaults.fps || 30);
  }, [lyricsSettings, initialized]);

  const styles = lyricsSettings?.styles?.length ? lyricsSettings.styles : FALLBACK_STYLES;
  const selectedStyle = styles.find((item) => item.id === style) ?? styles[0];
  const formats = lyricsSettings?.formats ?? [
    { id: "9:16", width: 1080, height: 1920, label: "9:16 · Vertical" },
    { id: "1:1", width: 1080, height: 1080, label: "1:1 · Square" },
    { id: "16:9", width: 1920, height: 1080, label: "16:9 · Landscape" },
  ];
  const formatInfo = formats.find((item) => item.id === format) ?? formats[0];
  const rateOptions = lyricsSettings?.fps ?? [30, 60];
  const maxMb = lyricsSettings?.max_audio_mb ?? 80;
  const maxDuration = Math.round(lyricsSettings?.max_duration_s ?? 240);

  const styleLabel = (item: LyricStyleInfo) => {
    const key = `lyric.style.${item.id}.label`;
    const value = t(key);
    return value === key ? item.label : value;
  };
  const styleDescription = (item: LyricStyleInfo) => {
    const key = `lyric.style.${item.id}.description`;
    const value = t(key);
    return value === key ? item.description : value;
  };
  const formatLabel = (item: { id: string; label: string }) => {
    const key = `lyric.format.${item.id}.label`;
    const value = t(key);
    return value === key ? item.label : value;
  };

  const mutation = useMutation({
    mutationFn: (form: FormData) => api.createLyric(form),
    onSuccess: ({ lyric }) => {
      void queryClient.invalidateQueries({ queryKey: ["lyrics"] });
      navigate(`/lyrics/${lyric.id}`);
    },
  });

  const pickFile = (candidate: File | null) => {
    setFile(candidate);
    setLocalError("");
  };
  const onFileInput = (event: ChangeEvent<HTMLInputElement>) => {
    const candidate = event.target.files?.[0] ?? null;
    pickFile(candidate);
    event.target.value = "";
  };
  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    const candidate = event.dataTransfer.files?.[0] ?? null;
    if (candidate) pickFile(candidate);
  };

  const submit = () => {
    setLocalError("");
    if (!file) {
      setLocalError(t("lyric.new.fileRequired"));
      return;
    }
    const form = new FormData();
    form.append("file", file);
    form.append("title", title.trim());
    form.append("style", style);
    form.append("format", format);
    form.append("fps", String(fps));
    form.append("language", language === "auto" ? "" : language);
    form.append("auto_render", "true");
    mutation.mutate(form);
  };

  const colors = selectedStyle.colors;
  const sample = title.trim() || file?.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ") || t("lyric.new.previewSample");
  const aspectClass =
    format === "9:16"
      ? "aspect-[9/16] max-h-[470px] w-auto mx-auto"
      : format === "1:1"
        ? "aspect-square max-w-[330px] mx-auto"
        : "aspect-video w-full";
  const languageOptions = LANGUAGES.map((code) => ({
    value: code,
    label: languageLabel(code, intl, t("lyric.new.languageAuto")),
  }));

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/lyrics"
          className="mb-5 inline-flex items-center gap-1.5 text-[11px] text-dim transition-colors hover:text-muted"
        >
          <ArrowLeft size={12} /> {t("lyric.new.back")}
        </Link>
        <PageHeader
          eyebrow={t("lyric.new.eyebrow")}
          title={
            <>
              {t("lyric.new.titleA")}
              <em className="text-amber">{t("lyric.new.titleEm")}</em>
              {t("lyric.new.titleB")}
            </>
          }
          subtitle={t("lyric.new.subtitle")}
        />
      </div>

      {localError || mutation.isError ? (
        <ErrorBox message={localError || (mutation.error as Error | null)?.message || ""} />
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.25fr)_minmax(300px,0.75fr)] lg:items-start">
        <section className="panel space-y-6 p-6 sm:p-7">
          <div className="space-y-2">
            <span className="text-[13px] font-medium text-text/90">
              {t("lyric.new.fileLabel")}
            </span>
            <div
              onDragOver={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
              className={cn(
                "flex cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border border-dashed px-5 py-8 text-center transition-colors",
                dragging
                  ? "border-amber/60 bg-amber/10"
                  : "border-line bg-ink/40 hover:border-amber/35 hover:bg-raised/40",
              )}
              role="button"
              tabIndex={0}
              onClick={() => inputRef.current?.click()}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") inputRef.current?.click();
              }}
            >
              <span className="grid h-11 w-11 place-items-center rounded-full border border-line bg-raised text-amber">
                <Upload size={17} />
              </span>
              {file ? (
                <div className="space-y-1">
                  <p className="flex items-center justify-center gap-2 text-[13px] font-medium text-text">
                    <Music2 size={14} className="text-amber" />
                    <span className="max-w-[260px] truncate">{file.name}</span>
                    <span className="mono-num text-[11px] text-dim">
                      {fileSize(file.size)}
                    </span>
                  </p>
                  <p className="text-[11px] text-dim">{t("lyric.new.fileReplace")}</p>
                </div>
              ) : (
                <div className="space-y-1">
                  <p className="text-[13px] font-medium text-text">
                    {t("lyric.new.fileChoose")}
                  </p>
                  <p className="text-[11px] text-dim">
                    {t("lyric.new.fileDrop", { max: maxMb })}
                  </p>
                </div>
              )}
              {file ? (
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    pickFile(null);
                  }}
                  className="inline-flex items-center gap-1 rounded-full border border-line px-2.5 py-1 text-[10.5px] text-muted transition-colors hover:border-coral/40 hover:text-coral"
                >
                  <X size={11} /> {t("motion.new.audioRemove")}
                </button>
              ) : null}
            </div>
            <input
              ref={inputRef}
              type="file"
              accept="audio/*,video/*,.mp3,.m4a,.wav,.aac,.ogg,.flac,.opus,.mp4,.m4v,.mov,.mkv,.webm"
              className="sr-only"
              onChange={onFileInput}
            />
          </div>

          <div className="grid gap-5 sm:grid-cols-2">
            <Field label={t("lyric.new.titleLabel")} hint={t("lyric.new.titleHint")}>
              <Input
                value={title}
                onChange={(event) => setTitle(event.target.value.slice(0, 120))}
                placeholder={t("lyric.new.titlePlaceholder")}
                maxLength={120}
              />
            </Field>
            <Field label={t("lyric.new.languageLabel")} hint={t("lyric.new.languageHint")}>
              <Select
                value={language}
                onValueChange={setLanguage}
                options={languageOptions}
                ariaLabel={t("lyric.new.languageLabel")}
              />
            </Field>
          </div>

          <div className="space-y-2">
            <span className="text-[13px] font-medium text-text/90">
              {t("lyric.new.styleLabel")}
            </span>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {styles.map((item) => {
                const active = item.id === style;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setStyle(item.id)}
                    aria-pressed={active}
                    className={cn(
                      "flex flex-col items-start gap-2 rounded-xl border p-3 text-left transition-colors",
                      active
                        ? "border-amber/50 bg-amber/10"
                        : "border-line bg-ink/40 hover:border-line hover:bg-raised/50",
                    )}
                  >
                    <span className="flex items-center gap-1.5">
                      <span
                        className="h-5 w-5 rounded-full border border-white/15"
                        style={{ background: item.colors.ground }}
                      />
                      <span
                        className="h-4 w-4 rounded-full border border-white/15"
                        style={{ background: item.colors.accent }}
                      />
                      <span
                        className="h-4 w-4 rounded-full border border-white/15"
                        style={{ background: item.colors.accent2 }}
                      />
                    </span>
                    <span
                      className={cn(
                        "text-[12.5px] font-medium",
                        active ? "text-text" : "text-muted",
                      )}
                    >
                      {styleLabel(item)}
                    </span>
                    <span className="line-clamp-2 text-[10px] leading-snug text-dim">
                      {styleDescription(item)}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid gap-5 sm:grid-cols-2">
            <div className="space-y-2">
              <span className="text-[13px] font-medium text-text/90">
                {t("lyric.new.formatLabel")}
              </span>
              <Segmented
                value={format}
                onChange={setFormat}
                options={formats.map((item) => ({
                  value: item.id,
                  label: formatLabel(item).split(" · ")[0],
                  hint: `${item.width}×${item.height}`,
                }))}
              />
            </div>
            <div className="space-y-2">
              <span className="text-[13px] font-medium text-text/90">
                {t("lyric.new.fpsLabel")}
              </span>
              <Segmented
                value={String(fps)}
                onChange={(value) => setFps(Number(value))}
                options={rateOptions.map((value) => ({
                  value: String(value),
                  label: t("motion.new.fpsHint", { n: value }),
                }))}
              />
            </div>
          </div>

          <p className="max-w-xl rounded-xl border border-line-soft bg-ink/30 px-3.5 py-2.5 text-[11px] leading-relaxed text-dim">
            {t("lyric.new.fullTrackNote", { max: maxDuration })}
          </p>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-soft pt-5">
            <p className="max-w-md text-[10.5px] leading-relaxed text-dim">
              {t("lyric.new.note")}
            </p>
            <Button
              variant="primary"
              size="lg"
              onClick={submit}
              disabled={mutation.isPending || !file}
            >
              {mutation.isPending ? (
                <Loader2 size={15} className="animate-spin" />
              ) : (
                <Sparkles size={15} />
              )}
              {mutation.isPending ? t("lyric.new.submitting") : t("lyric.new.submit")}
            </Button>
          </div>
        </section>

        <aside className="panel space-y-4 p-5 lg:sticky lg:top-6">
          <div className="flex items-center justify-between gap-3">
            <p className="eyebrow">{t("lyric.new.previewLabel")}</p>
            <span className="mono-num text-[10px] text-dim">
              {formatInfo.width}×{formatInfo.height}
            </span>
          </div>
          <div
            className={cn(
              "relative flex flex-col items-center justify-center overflow-hidden rounded-2xl border border-line px-5 text-center",
              aspectClass,
            )}
            style={{
              background: `radial-gradient(circle at 28% 24%, ${colors.accent}55, transparent 56%), radial-gradient(circle at 72% 76%, ${colors.accent2}44, transparent 58%), ${colors.ground}`,
            }}
          >
            <span className="mono-num absolute left-3 top-3 rounded-full bg-black/25 px-2 py-0.5 text-[9px] uppercase tracking-[0.16em] text-white/55">
              {styleLabel(selectedStyle)}
            </span>
            <p
              className={cn(
                "leading-[1.04] tracking-[-0.01em]",
                format === "9:16" ? "text-[28px]" : "text-[24px]",
              )}
              style={{
                color: colors.ink,
                fontWeight: 850,
                textTransform: selectedStyle.uppercase ? "uppercase" : "none",
                textShadow:
                  selectedStyle.animation === "neon"
                    ? `0 0 18px ${colors.accent}aa`
                    : `0 2px 0 ${colors.outline}`,
              }}
            >
              <span className="block">{sample}</span>
              <span
                className="mt-1 block"
                style={{
                  color: colors.accent,
                  textShadow:
                    selectedStyle.animation === "neon"
                      ? `0 0 22px ${colors.accent}bb`
                      : `0 2px 0 ${colors.outline}`,
                }}
              >
                {t("lyric.new.previewSampleLine2")}
              </span>
            </p>
            <div
              className="absolute inset-x-6 bottom-5 flex items-end justify-center gap-1 opacity-70"
              aria-hidden
            >
              {Array.from({ length: 18 }).map((_, index) => (
                <span
                  key={index}
                  className="w-1.5 rounded-full"
                  style={{
                    height: `${8 + ((index * 7) % 20)}px`,
                    background: index % 2 === 0 ? colors.accent : colors.accent2,
                    opacity: 0.75,
                  }}
                />
              ))}
            </div>
          </div>
          <div className="space-y-1 border-t border-line-soft pt-3">
            <p className="text-[12px] font-medium text-text">
              {styleLabel(selectedStyle)}
            </p>
            <p className="text-[11px] leading-relaxed text-dim">
              {styleDescription(selectedStyle)}
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
