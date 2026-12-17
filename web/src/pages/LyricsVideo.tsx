import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Download,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  Trash2,
  Wand2,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { LyricTimeline } from "../components/LyricTimeline";
import { ErrorBox } from "../components/PageHeader";
import { StatusPill } from "../components/StatusPill";
import { Button, buttonVariants } from "../components/ui/button";
import { Dialog } from "../components/ui/dialog";
import { Field, Input } from "../components/ui/input";
import { Progress, Skeleton } from "../components/ui/progress";
import { Segmented } from "../components/ui/segmented";
import { Select } from "../components/ui/select";
import { useI18n } from "../i18n";
import {
  api,
  type LyricLinePatch,
  type LyricPatchBody,
  type LyricPayload,
  type LyricSequence,
  type LyricVideo,
} from "../lib/api";
import { cn } from "../lib/cn";
import { duration as formatDuration, relativeDate } from "../lib/format";
import {
  FALLBACK_STYLES,
  LANGUAGES,
  languageLabel,
  normalizeLyricSequences,
} from "../lib/lyrics";

interface LineDraft {
  key: string;
  text: string;
  start: string;
  end: string;
}

interface Draft {
  title: string;
  style: string;
  format: string;
  fps: number;
  language: string;
  duration: number;
  sequences: LyricSequence[];
  lines: LineDraft[];
  base: string;
  serverKey: string;
}

let lineKeySeed = 0;
const nextLineKey = () => `line-${++lineKeySeed}`;

const round3 = (value: number) => Math.round(value * 1000) / 1000;

function parseNumber(value: string, fallback: number): number {
  const clean = value.trim().replace(",", ".");
  if (!clean) return fallback;
  const number = Number(clean);
  return Number.isFinite(number) ? number : fallback;
}

function serverLines(lyric: LyricVideo): LyricLinePatch[] {
  return (lyric.script?.lines ?? []).map((line) => ({
    text: line.text,
    start: round3(line.start),
    end: round3(line.end),
  }));
}

function canonicalFromLyric(lyric: LyricVideo): string {
  const duration = lyric.duration_s || lyric.duration || 0;
  return JSON.stringify({
    title: lyric.title,
    style: lyric.style,
    format: lyric.format,
    fps: lyric.fps,
    language: lyric.language || "",
    sequences: normalizeLyricSequences(lyric.sequences ?? [], duration),
    lines: serverLines(lyric),
  });
}

function canonicalFromDraft(draft: Draft): string {
  return JSON.stringify({
    title: draft.title.trim(),
    style: draft.style,
    format: draft.format,
    fps: draft.fps,
    language: draft.language === "auto" ? "" : draft.language,
    sequences: normalizeLyricSequences(draft.sequences, draft.duration),
    lines: draft.lines
      .filter((line) => line.text.trim())
      .map((line) => ({
        text: line.text.trim(),
        start: round3(parseNumber(line.start, 0)),
        end: round3(parseNumber(line.end, 0)),
      })),
  });
}

function makeDraft(lyric: LyricVideo): Draft {
  const lines: LineDraft[] = (lyric.script?.lines ?? []).map((line) => ({
    key: nextLineKey(),
    text: line.text,
    start: String(round3(line.start)),
    end: String(round3(line.end)),
  }));
  const draft: Draft = {
    title: lyric.title,
    style: lyric.style,
    format: lyric.format,
    fps: lyric.fps,
    language: lyric.language || "auto",
    duration: lyric.duration_s || lyric.duration || 0,
    sequences: normalizeLyricSequences(lyric.sequences ?? [], lyric.duration_s || lyric.duration || 0),
    lines,
    base: "",
    serverKey: canonicalFromLyric(lyric),
  };
  return { ...draft, base: canonicalFromDraft(draft) };
}

function buildBody(draft: Draft): { body?: LyricPatchBody; error?: string } {
  const title = draft.title.trim();
  if (!title) return { error: "Title required" };
  const lines: LyricLinePatch[] = [];
  for (const row of draft.lines) {
    const text = row.text.trim();
    if (!text) continue;
    const start = parseNumber(row.start, Number.NaN);
    const end = parseNumber(row.end, Number.NaN);
    if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start) {
      return { error: "lines" };
    }
    lines.push({ text, start: round3(start), end: round3(end) });
  }
  lines.sort((a, b) => a.start - b.start);
  return {
    body: {
      title,
      style: draft.style,
      format: draft.format,
      fps: draft.fps,
      language: draft.language === "auto" ? "" : draft.language,
      sequences: normalizeLyricSequences(draft.sequences, draft.duration),
      lines,
    },
  };
}

export default function LyricsVideo() {
  const { lyricId = "" } = useParams();
  const { t, intl } = useI18n();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const settingsQuery = useQuery({
    queryKey: ["settings"],
    queryFn: api.settings,
    staleTime: 60_000,
  });
  const query = useQuery({
    queryKey: ["lyric", lyricId],
    queryFn: () => api.lyric(lyricId),
    refetchInterval: (q) => {
      const item = q.state.data?.lyric;
      const currentJob = q.state.data?.job;
      const busy =
        (item && ["queued", "processing", "rendering"].includes(item.status)) ||
        (currentJob && ["queued", "running"].includes(currentJob.status));
      return busy ? 1100 : false;
    },
  });

  const waveformQuery = useQuery({
    queryKey: ["lyric-waveform", lyricId],
    queryFn: () => api.lyricWaveform(lyricId, 320),
    enabled: Boolean(query.data?.lyric?.has_audio),
    staleTime: Infinity,
  });

  const lyric = query.data?.lyric;
  const job = query.data?.job;
  const lyricsSettings = settingsQuery.data?.lyrics;
  const styles = lyricsSettings?.styles?.length ? lyricsSettings.styles : FALLBACK_STYLES;
  const formats = lyricsSettings?.formats ?? [
    { id: "9:16", width: 1080, height: 1920, label: "9:16 · Vertical" },
    { id: "1:1", width: 1080, height: 1080, label: "1:1 · Square" },
    { id: "16:9", width: 1920, height: 1080, label: "16:9 · Landscape" },
  ];

  const audioRef = useRef<HTMLAudioElement>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [tab, setTab] = useState<"edit" | "look">("edit");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [action, setAction] = useState<null | "render" | "transcribe">(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmRetranscribe, setConfirmRetranscribe] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [selectedSequence, setSelectedSequence] = useState<number | null>(null);

  useEffect(() => {
    setCurrentTime(0);
    setSelectedSequence(null);
  }, [lyricId]);

  useEffect(() => {
    if (!lyric) return;
    setDraft((previous) => {
      if (!previous) return makeDraft(lyric);
      const key = canonicalFromLyric(lyric);
      if (previous.serverKey === key) return previous;
      const dirty = canonicalFromDraft(previous) !== previous.base;
      if (!dirty) return makeDraft(lyric);
      return previous;
    });
  }, [lyric]);

  const applyPayload = (payload: LyricPayload) => {
    queryClient.setQueryData(["lyric", lyricId], payload);
    setDraft(payload.lyric ? makeDraft(payload.lyric) : null);
    setSelectedSequence(null);
    void queryClient.invalidateQueries({ queryKey: ["lyric", lyricId] });
    void queryClient.invalidateQueries({ queryKey: ["lyrics"] });
  };

  const saveMutation = useMutation({
    mutationFn: (body: LyricPatchBody) => api.patchLyric(lyricId, body),
    onSuccess: (payload) => {
      applyPayload(payload);
      setNotice(t("lyric.video.saved"));
      setError("");
    },
    onError: (err) => setError((err as Error).message),
  });

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteLyric(lyricId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["lyrics"] });
      navigate("/lyrics");
    },
    onError: (err) => setError((err as Error).message),
  });

  if (query.isPending) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-20 w-full max-w-lg" />
        <div className="grid gap-5 lg:grid-cols-[minmax(260px,360px)_minmax(0,1fr)]">
          <Skeleton className="h-[440px] w-full" />
          <Skeleton className="h-[440px] w-full" />
        </div>
      </div>
    );
  }
  if (query.isError || !lyric) {
    return <ErrorBox message={query.error ? (query.error as Error).message : "—"} />;
  }

  const selectedStyle = styles.find((item) => item.id === (draft?.style ?? lyric.style)) ?? styles[0];
  const colors = selectedStyle.colors;
  const formatInfo =
    formats.find((item) => item.id === (draft?.format ?? lyric.format)) ?? formats[0];
  const styleLabel = (item: (typeof styles)[number]) => {
    const key = `lyric.style.${item.id}.label`;
    const value = t(key);
    return value === key ? item.label : value;
  };
  const styleDescription = (item: (typeof styles)[number]) => {
    const key = `lyric.style.${item.id}.description`;
    const value = t(key);
    return value === key ? item.description : value;
  };
  const formatLabel = (item: { id: string; label: string }) => {
    const key = `lyric.format.${item.id}.label`;
    const value = t(key);
    return value === key ? item.label : value;
  };

  const jobActive = job && (job.status === "queued" || job.status === "running");
  const busy =
    ["queued", "processing", "rendering"].includes(lyric.status) || Boolean(jobActive);
  const locked = busy || Boolean(action) || saveMutation.isPending;
  const dirty = draft ? canonicalFromDraft(draft) !== draft.base : false;
  const activeFormat = draft?.format ?? lyric.format;
  const aspectClass =
    activeFormat === "9:16"
      ? "aspect-[9/16] w-full max-w-[320px] mx-auto"
      : activeFormat === "1:1"
        ? "aspect-square w-full max-w-[340px] mx-auto"
        : "aspect-video w-full";
  const progress = Math.max(0, Math.min(1, job?.progress ?? lyric.progress ?? 0));
  const stageText = job?.message || job?.stage || lyric.stage || t("lyric.video.waitingTitle");
  const languageOptions = LANGUAGES.map((code) => ({
    value: code,
    label: languageLabel(code, intl, t("lyric.new.languageAuto")),
  }));

  const updateDraft = (patch: Partial<Draft>) => {
    setNotice("");
    setDraft((previous) => (previous ? { ...previous, ...patch } : previous));
  };
  const updateLine = (index: number, patch: Partial<LineDraft>) => {
    setNotice("");
    setDraft((previous) =>
      previous
        ? {
            ...previous,
            lines: previous.lines.map((line, position) =>
              position === index ? { ...line, ...patch } : line,
            ),
          }
        : previous,
    );
  };
  const addLine = () => {
    setNotice("");
    setDraft((previous) => {
      if (!previous) return previous;
      const last = previous.lines[previous.lines.length - 1];
      const start = last ? parseNumber(last.end, 0) : 0;
      return {
        ...previous,
        lines: [
          ...previous.lines,
          {
            key: nextLineKey(),
            text: "",
            start: String(round3(start)),
            end: String(round3(start + 2)),
          },
        ],
      };
    });
  };
  const removeLine = (index: number) => {
    setNotice("");
    setDraft((previous) =>
      previous
        ? { ...previous, lines: previous.lines.filter((_, position) => position !== index) }
        : previous,
    );
  };

  const setSequences = (sequences: LyricSequence[]) => {
    setNotice("");
    setDraft((previous) =>
      previous
        ? {
            ...previous,
            sequences: normalizeLyricSequences(sequences, previous.duration),
          }
        : previous,
    );
  };
  const seek = (time: number) => {
    const audio = audioRef.current;
    if (audio) {
      const bounded = Math.max(0, Math.min(lyric.duration_s || lyric.duration, time));
      audio.currentTime = bounded;
      setCurrentTime(bounded);
    } else {
      setCurrentTime(Math.max(0, time));
    }
  };
  const addSequenceRange = (range: LyricSequence) => {
    if (!draft) return;
    const next = normalizeLyricSequences([...draft.sequences, range], draft.duration);
    setSequences(next);
    const index = next.findIndex(
      (item) =>
        Math.abs(item.start - range.start) < 0.06 && Math.abs(item.end - range.end) < 0.06,
    );
    setSelectedSequence(index >= 0 ? index : null);
  };
  const addHook = () => {
    if (!draft) return;
    const length = Math.min(15, draft.duration);
    if (length <= 0) return;
    const start = Math.max(
      0,
      Math.min(draft.duration - length, currentTime - length / 2),
    );
    addSequenceRange({ start: round3(start), end: round3(start + length) });
  };
  const addSequence = () => {
    if (!draft) return;
    const duration = draft.duration;
    if (duration <= 0) return;
    const span = Math.min(15, Math.max(2, duration / 2));
    let start = Math.max(0, Math.min(duration - 0.4, currentTime));
    let end = Math.min(duration, start + span);
    if (end - start < 0.4) {
      start = Math.max(0, duration - span);
      end = duration;
    }
    addSequenceRange({ start: round3(start), end: round3(end) });
  };
  const keepAll = () => {
    setSelectedSequence(null);
    setSequences([]);
  };
  const updateSelectedSequence = (patch: Partial<LyricSequence>) => {
    if (!draft || selectedSequence === null) return;
    const current = draft.sequences[selectedSequence];
    if (!current) return;
    let start =
      patch.start !== undefined
        ? Math.max(0, Math.min(draft.duration - 0.4, patch.start))
        : current.start;
    let end =
      patch.end !== undefined
        ? Math.max(0, Math.min(draft.duration, patch.end))
        : current.end;
    if (end - start < 0.4) {
      if (patch.start !== undefined) {
        start = Math.max(0, end - 0.4);
      } else {
        end = Math.min(draft.duration, start + 0.4);
      }
    }
    if (end <= start) return;
    const next = draft.sequences.map((item, index) =>
      index === selectedSequence ? { start: round3(start), end: round3(end) } : item,
    );
    setSequences(next);
  };
  const deleteSelectedSequence = () => {
    if (!draft || selectedSequence === null) return;
    const next = draft.sequences.filter((_, index) => index !== selectedSequence);
    setSequences(next);
    setSelectedSequence(null);
  };

  const validate = (): LyricPatchBody | null => {
    if (!draft) return null;
    const built = buildBody(draft);
    if (!built.body) {
      setError(
        built.error === "lines"
          ? t("lyric.video.linesError")
          : t("lyric.video.titleRequired"),
      );
      return null;
    }
    return built.body;
  };

  const runSave = () => {
    setError("");
    const body = validate();
    if (!body) return;
    saveMutation.mutate(body);
  };

  const runRender = async () => {
    if (!draft) return;
    setError("");
    setNotice("");
    const body = validate();
    if (!body) return;
    setAction("render");
    try {
      let source: LyricVideo = lyric;
      if (dirty) {
        const patched = await api.patchLyric(lyricId, body);
        source = patched.lyric;
        applyPayload(patched);
      }
      if (!source.script) {
        setError(t("lyric.video.needScript"));
        return;
      }
      const started = await api.renderLyric(lyricId);
      applyPayload(started);
    } catch (err) {
      setError((err as Error).message);
      void queryClient.invalidateQueries({ queryKey: ["lyric", lyricId] });
    } finally {
      setAction(null);
    }
  };

  const runTranscribe = async () => {
    setConfirmRetranscribe(false);
    setError("");
    setNotice("");
    setAction("transcribe");
    try {
      const payload = await api.transcribeLyric(lyricId);
      applyPayload(payload);
    } catch (err) {
      setError((err as Error).message);
      void queryClient.invalidateQueries({ queryKey: ["lyric", lyricId] });
    } finally {
      setAction(null);
    }
  };

  const sampleLine =
    (draft?.lines.find((line) => line.text.trim())?.text ?? lyric.script?.lines[0]?.text ?? "")
      .trim() || t("lyric.new.previewSample");
  const styleBackground = `radial-gradient(circle at 28% 24%, ${colors.accent}55, transparent 56%), radial-gradient(circle at 72% 76%, ${colors.accent2}44, transparent 58%), ${colors.ground}`;
  const timelineLines = draft
    ? draft.lines
        .filter((line) => line.text.trim())
        .map((line) => ({
          text: line.text.trim(),
          start: parseNumber(line.start, 0),
          end: parseNumber(line.end, 0),
        }))
        .filter((line) => line.end > line.start)
    : [];
  const keptDuration = draft
    ? draft.sequences.length
      ? draft.sequences.reduce((total, sequence) => total + (sequence.end - sequence.start), 0)
      : draft.duration
    : lyric.render_duration || lyric.duration_s || lyric.duration;
  const waveformPeaks = waveformQuery.data?.peaks ?? [];

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/lyrics"
          className="mb-5 inline-flex items-center gap-1.5 text-[11px] text-dim transition-colors hover:text-muted"
        >
          <ArrowLeft size={12} /> {t("lyric.video.back")}
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="break-words font-display text-[32px] leading-[1.05] tracking-[-0.01em] sm:text-[38px]">
                {draft?.title.trim() || lyric.title || t("lyric.video.untitled")}
              </h1>
              <StatusPill status={lyric.status} />
            </div>
            <p className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-dim">
              <span>{styleLabel(selectedStyle)}</span>
              <span>{formatLabel(formatInfo)}</span>
              <span>{draft?.fps ?? lyric.fps} fps</span>
              <span>
                {t("lyric.video.metaWords")}: {lyric.word_count}
              </span>
              <span>
                {t("lyric.video.metaBpm")}:{" "}
                {lyric.script?.bpm ? `${Math.round(lyric.script.bpm)} BPM` : t("lyric.video.bpmUnknown")}
              </span>
              {lyric.rendered_at ? (
                <span>
                  {t("lyric.video.renderedAt", { date: relativeDate(lyric.rendered_at) })}
                </span>
              ) : null}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {lyric.status === "ready" && lyric.output_url ? (
              <a
                href={lyric.output_url}
                download
                className={buttonVariants({ variant: "primary", size: "sm" })}
              >
                <Download size={13} /> {t("lyric.video.download")}
              </a>
            ) : null}
            <Button
              variant="danger"
              size="sm"
              onClick={() => setConfirmDelete(true)}
              disabled={locked}
            >
              <Trash2 size={13} /> {t("lyric.video.delete")}
            </Button>
          </div>
        </div>
      </div>

      {error ? <ErrorBox message={error} /> : null}
      {notice ? <p className="text-[12px] text-mint">{notice}</p> : null}

      {draft ? (
        <section className="panel space-y-3 p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="eyebrow">{t("lyric.video.sequencesLabel")}</p>
              <p className="mt-1 max-w-2xl text-[11px] leading-relaxed text-dim">
                {t("lyric.video.sequencesHint")}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="mono-num text-[10px] text-dim">
                {t("lyric.video.keptDuration", {
                  kept: formatDuration(keptDuration),
                  total: formatDuration(lyric.duration_s),
                })}
              </span>
              <Button
                variant="secondary"
                size="sm"
                onClick={keepAll}
                disabled={locked || draft.sequences.length === 0}
              >
                {t("lyric.video.keepAll")}
              </Button>
              <Button variant="secondary" size="sm" onClick={addHook} disabled={locked}>
                {t("lyric.video.hook15")}
              </Button>
              <Button variant="ghost" size="sm" onClick={addSequence} disabled={locked}>
                <Plus size={13} /> {t("lyric.video.addSequence")}
              </Button>
            </div>
          </div>

          <LyricTimeline
            duration={draft.duration}
            peaks={waveformPeaks}
            lines={timelineLines}
            sequences={draft.sequences}
            selected={selectedSequence}
            onSelect={setSelectedSequence}
            onChange={setSequences}
            currentTime={currentTime}
            onSeek={seek}
            disabled={locked}
          />

          {selectedSequence !== null && draft.sequences[selectedSequence] ? (
            <div className="flex flex-wrap items-center gap-2 border-t border-line-soft pt-3">
              <span className="text-[11px] text-muted">
                {t("lyric.video.selectedSequence")} {selectedSequence + 1}
              </span>
              <label className="flex items-center gap-1.5 text-[10.5px] text-dim">
                {t("lyric.video.lineStart")}
                <Input
                  type="number"
                  min={0}
                  max={draft.duration}
                  step={0.1}
                  value={draft.sequences[selectedSequence].start}
                  disabled={locked}
                  onChange={(event) => {
                    const value = event.target.valueAsNumber;
                    if (Number.isFinite(value)) updateSelectedSequence({ start: value });
                  }}
                  className="mono-num h-8 w-[86px] px-2 text-[11px]"
                />
              </label>
              <label className="flex items-center gap-1.5 text-[10.5px] text-dim">
                {t("lyric.video.lineEnd")}
                <Input
                  type="number"
                  min={0}
                  max={draft.duration}
                  step={0.1}
                  value={draft.sequences[selectedSequence].end}
                  disabled={locked}
                  onChange={(event) => {
                    const value = event.target.valueAsNumber;
                    if (Number.isFinite(value)) updateSelectedSequence({ end: value });
                  }}
                  className="mono-num h-8 w-[86px] px-2 text-[11px]"
                />
              </label>
              <Button
                variant="ghost"
                size="sm"
                onClick={deleteSelectedSequence}
                disabled={locked}
              >
                <Trash2 size={12} /> {t("lyric.video.deleteSequence")}
              </Button>
            </div>
          ) : null}
        </section>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(270px,370px)_minmax(0,1fr)] lg:items-start">
        <aside className="panel space-y-4 p-4 sm:p-5 lg:sticky lg:top-6">
          <div className="flex items-center justify-between gap-3">
            <p className="eyebrow">{t("lyric.video.previewLabel")}</p>
            <span className="mono-num text-[10px] text-dim">{lyric.format}</span>
          </div>

          {lyric.status === "ready" && lyric.output_url ? (
            <video
              key={`${lyric.output_url}-${lyric.rendered_at}`}
              src={lyric.output_url}
              poster={lyric.poster_url || undefined}
              controls
              playsInline
              className={cn("rounded-2xl border border-line bg-ink object-contain", aspectClass)}
            />
          ) : busy ? (
            <div
              className={cn(
                "relative flex flex-col items-center justify-center overflow-hidden rounded-2xl border border-line px-5 text-center",
                aspectClass,
              )}
              style={{ background: styleBackground }}
            >
              <Loader2 size={26} className="animate-spin text-white/85" />
              <p className="mt-4 max-w-[240px] text-[13px] font-medium text-white/90">
                {lyric.status === "processing" || lyric.status === "queued"
                  ? t("lyric.video.transcribingTitle")
                  : t("lyric.video.renderingTitle")}
              </p>
              <p className="mt-1.5 max-w-[240px] text-[11px] leading-relaxed text-white/60">
                {stageText}
              </p>
              <div className="mt-4 w-48">
                <Progress value={progress} />
              </div>
              <span className="mono-num mt-2 text-[10px] text-white/50">
                {Math.round(progress * 100)} %
              </span>
            </div>
          ) : lyric.status === "failed" ? (
            <div
              className={cn(
                "flex flex-col items-center justify-center rounded-2xl border border-coral/30 bg-coral/5 px-5 text-center",
                aspectClass,
              )}
            >
              <p className="font-display text-2xl text-coral">{t("lyric.video.failedTitle")}</p>
              <p className="mt-2 max-w-xs text-[12px] leading-relaxed text-muted">
                {lyric.error || t("lyric.video.needScript")}
              </p>
            </div>
          ) : (
            <div
              className={cn(
                "relative flex flex-col items-center justify-center overflow-hidden rounded-2xl border border-line px-5 text-center",
                aspectClass,
              )}
              style={{ background: styleBackground }}
            >
              {lyric.poster_url ? (
                <img src={lyric.poster_url} alt="" className="h-full w-full object-contain" />
              ) : (
                <p
                  className="leading-[1.05] tracking-[-0.01em]"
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
                  {sampleLine}
                </p>
              )}
            </div>
          )}

          {lyric.has_audio ? (
            <div className="space-y-1.5 border-t border-line-soft pt-3">
              <p className="eyebrow">{t("lyric.video.audioLabel")}</p>
              <audio
                ref={audioRef}
                controls
                src={lyric.audio_url}
                className="w-full"
                onTimeUpdate={(event) => setCurrentTime(event.currentTarget.currentTime)}
                onSeeked={(event) => setCurrentTime(event.currentTarget.currentTime)}
              />
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-2 border-t border-line-soft pt-3">
            <div className="rounded-xl bg-ink/40 px-3 py-2">
              <p className="text-[9.5px] uppercase tracking-[0.14em] text-dim">
                {t("lyric.video.metaDuration")}
              </p>
              <p className="mono-num mt-0.5 text-[13px] text-text">
                {formatDuration(lyric.duration_s)}
              </p>
              {lyric.has_sequences ? (
                <p className="mono-num mt-0.5 text-[10px] text-amber">
                  → {formatDuration(keptDuration)}
                </p>
              ) : null}
            </div>
            <div className="rounded-xl bg-ink/40 px-3 py-2">
              <p className="text-[9.5px] uppercase tracking-[0.14em] text-dim">
                {t("lyric.video.linesLabel", { n: lyric.line_count })}
              </p>
              <p className="mono-num mt-0.5 text-[13px] text-text">
                {lyric.line_count} · {t("lyric.list.words", { n: lyric.word_count })}
              </p>
            </div>
          </div>
        </aside>

        <section className="panel space-y-5 p-5 sm:p-6">
          <Segmented
            value={tab}
            onChange={setTab}
            options={[
              { value: "edit", label: t("lyric.video.tabs.edit") },
              { value: "look", label: t("lyric.video.tabs.look") },
            ]}
          />

          {draft ? (
            <>
              {tab === "edit" ? (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <div>
                      <p className="text-[13px] font-medium text-text/90">
                        {t("lyric.video.linesLabel", { n: draft.lines.length })}
                      </p>
                      <p className="mt-0.5 text-[10.5px] text-dim">
                        {t("lyric.video.linesHint")}
                      </p>
                    </div>
                    <Button variant="secondary" size="sm" onClick={addLine} disabled={locked}>
                      <Plus size={13} /> {t("lyric.video.addLine")}
                    </Button>
                  </div>

                  {draft.lines.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-line bg-ink/30 px-4 py-8 text-center text-[12px] leading-relaxed text-dim">
                      {lyric.script ? t("lyric.video.noLines") : t("lyric.video.manualHint")}
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {draft.lines.map((line, index) => (
                        <div
                          key={line.key}
                          className="flex flex-wrap items-center gap-2 rounded-xl border border-line-soft bg-ink/30 p-2.5"
                        >
                          <span className="mono-num w-5 shrink-0 text-[10px] text-dim">
                            {String(index + 1).padStart(2, "0")}
                          </span>
                          <Input
                            aria-label={t("lyric.video.lineStart")}
                            title={t("lyric.video.lineStart")}
                            inputMode="decimal"
                            value={line.start}
                            disabled={locked}
                            onChange={(event) =>
                              updateLine(index, {
                                start: event.target.value.replace(/[^0-9.,]/g, ""),
                              })
                            }
                            className="mono-num h-8 w-[70px] shrink-0 px-2 text-[11px]"
                          />
                          <span className="text-[11px] text-dim">→</span>
                          <Input
                            aria-label={t("lyric.video.lineEnd")}
                            title={t("lyric.video.lineEnd")}
                            inputMode="decimal"
                            value={line.end}
                            disabled={locked}
                            onChange={(event) =>
                              updateLine(index, {
                                end: event.target.value.replace(/[^0-9.,]/g, ""),
                              })
                            }
                            className="mono-num h-8 w-[70px] shrink-0 px-2 text-[11px]"
                          />
                          <Input
                            aria-label={t("lyric.video.lineText")}
                            value={line.text}
                            disabled={locked}
                            onChange={(event) => updateLine(index, { text: event.target.value })}
                            placeholder={t("lyric.video.lineText")}
                            className="h-8 min-w-[150px] flex-1 px-2.5 text-[12.5px]"
                          />
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => removeLine(index)}
                            disabled={locked}
                            aria-label={t("lyric.video.removeLine")}
                            title={t("lyric.video.removeLine")}
                            className="h-8 w-8 shrink-0"
                          >
                            <X size={13} />
                          </Button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div className="space-y-5">
                  <Field label={t("lyric.video.titleLabel")}>
                    <Input
                      value={draft.title}
                      disabled={locked}
                      onChange={(event) => updateDraft({ title: event.target.value.slice(0, 120) })}
                      maxLength={120}
                    />
                  </Field>

                  <div className="space-y-2">
                    <span className="text-[13px] font-medium text-text/90">
                      {t("lyric.video.styleLabel")}
                    </span>
                    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                      {styles.map((item) => {
                        const active = item.id === draft.style;
                        return (
                          <button
                            key={item.id}
                            type="button"
                            disabled={locked}
                            onClick={() => updateDraft({ style: item.id })}
                            aria-pressed={active}
                            className={cn(
                              "flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-[11.5px] transition-colors disabled:opacity-60",
                              active
                                ? "border-amber/50 bg-amber/10 text-text"
                                : "border-line bg-ink/40 text-muted hover:border-line hover:text-text",
                            )}
                          >
                            <span className="flex shrink-0 -space-x-1">
                              <span
                                className="h-4 w-4 rounded-full border border-white/15"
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
                            <span className="truncate">{styleLabel(item)}</span>
                          </button>
                        );
                      })}
                    </div>
                    <p className="text-[10.5px] leading-relaxed text-dim">
                      {styleDescription(selectedStyle)}
                    </p>
                  </div>

                  <div className="grid gap-5 sm:grid-cols-2">
                    <div className="space-y-2">
                      <span className="text-[13px] font-medium text-text/90">
                        {t("lyric.video.formatLabel")}
                      </span>
                      <Segmented
                        value={draft.format}
                        onChange={(value) => updateDraft({ format: value })}
                        options={formats.map((item) => ({
                          value: item.id,
                          label: formatLabel(item).split(" · ")[0],
                        }))}
                      />
                    </div>
                    <div className="space-y-2">
                      <span className="text-[13px] font-medium text-text/90">
                        {t("lyric.video.fpsLabel")}
                      </span>
                      <Segmented
                        value={String(draft.fps)}
                        onChange={(value) => updateDraft({ fps: Number(value) })}
                        options={(lyricsSettings?.fps ?? [30, 60]).map((value) => ({
                          value: String(value),
                          label: t("motion.new.fpsHint", { n: value }),
                        }))}
                      />
                    </div>
                  </div>

                  <Field label={t("lyric.new.languageLabel")} className="max-w-sm">
                    <Select
                      value={draft.language}
                      onValueChange={(value) => updateDraft({ language: value })}
                      options={languageOptions}
                      ariaLabel={t("lyric.new.languageLabel")}
                    />
                  </Field>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line-soft pt-5">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setConfirmRetranscribe(true)}
                    disabled={locked}
                  >
                    <RotateCcw size={13} /> {t("lyric.video.retranscribe")}
                  </Button>
                  {lyric.status === "failed" && lyric.script ? (
                    <Button variant="secondary" size="sm" onClick={runRender} disabled={locked}>
                      <RefreshCw size={13} /> {t("lyric.video.retry")}
                    </Button>
                  ) : null}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {dirty ? (
                    <span className="text-[10.5px] text-amber">
                      {t("lyric.video.editedBadge")}
                    </span>
                  ) : null}
                  <Button
                    variant="secondary"
                    size="md"
                    onClick={runSave}
                    disabled={locked || !dirty}
                  >
                    {saveMutation.isPending ? (
                      <Loader2 size={14} className="animate-spin" />
                    ) : (
                      <Save size={14} />
                    )}
                    {saveMutation.isPending ? t("lyric.video.saving") : t("lyric.video.save")}
                  </Button>
                  <Button
                    variant="primary"
                    size="md"
                    onClick={runRender}
                    disabled={
                      locked ||
                      !(lyric.script || draft.lines.some((line) => line.text.trim()))
                    }
                  >
                    {action === "render" ? (
                      <Loader2 size={14} className="animate-spin" />
                    ) : (
                      <Wand2 size={14} />
                    )}
                    {action === "render" ? t("lyric.video.rendering") : t("lyric.video.render")}
                  </Button>
                </div>
              </div>
            </>
          ) : (
            <Skeleton className="h-64 w-full" />
          )}
        </section>
      </div>

      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t("lyric.video.deleteTitle")}
        description={t("lyric.video.deleteBody")}
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
            {t("common.cancel")}
          </Button>
          <Button
            variant="danger"
            onClick={() => deleteMutation.mutate()}
            disabled={deleteMutation.isPending}
          >
            {deleteMutation.isPending ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <Trash2 size={14} />
            )}
            {t("lyric.video.deleteConfirm")}
          </Button>
        </div>
      </Dialog>

      <Dialog
        open={confirmRetranscribe}
        onOpenChange={setConfirmRetranscribe}
        title={t("lyric.video.retranscribeTitle")}
        description={t("lyric.video.retranscribeBody")}
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmRetranscribe(false)}>
            {t("common.cancel")}
          </Button>
          <Button variant="secondary" onClick={runTranscribe} disabled={Boolean(action)}>
            {action === "transcribe" ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <RotateCcw size={14} />
            )}
            {t("lyric.video.retranscribeConfirm")}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
