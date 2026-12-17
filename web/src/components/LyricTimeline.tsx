import { useRef, useState, type PointerEvent as ReactPointerEvent } from "react";

import { useI18n } from "../i18n";
import type { LyricSequence } from "../lib/api";
import { cn } from "../lib/cn";
import { normalizeLyricSequences } from "../lib/lyrics";

export interface LyricTimelineLine {
  text: string;
  start: number;
  end: number;
}

interface LyricTimelineProps {
  duration: number;
  peaks: number[];
  lines: LyricTimelineLine[];
  sequences: LyricSequence[];
  selected: number | null;
  onSelect: (index: number | null) => void;
  onChange: (sequences: LyricSequence[]) => void;
  currentTime: number;
  onSeek: (time: number) => void;
  disabled?: boolean;
}

type DragMode = "create" | "move" | "resize-start" | "resize-end";

interface DragState {
  mode: DragMode;
  index: number;
  originX: number;
  startTime: number;
  origStart: number;
  origEnd: number;
  pointerId: number;
}

const TICK_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600];

function clock(seconds: number): string {
  const value = Math.max(0, Math.round(seconds));
  if (value < 60) return `${value}s`;
  const minutes = Math.floor(value / 60);
  return `${minutes}:${String(value % 60).padStart(2, "0")}`;
}

export function LyricTimeline({
  duration,
  peaks,
  lines,
  sequences,
  selected,
  onSelect,
  onChange,
  currentTime,
  onSeek,
  disabled = false,
}: LyricTimelineProps) {
  const { t } = useI18n();
  const trackRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef<DragState | null>(null);
  const previewRef = useRef<LyricSequence[] | null>(null);
  const draftRef = useRef<{ start: number; end: number } | null>(null);
  const [draft, setDraft] = useState<{ start: number; end: number } | null>(null);
  const [preview, setPreview] = useState<LyricSequence[] | null>(null);

  const safeDuration = Math.max(0.1, duration);
  const shown = preview ?? sequences;
  const width = peaks.length || 1;
  const playhead = Math.max(0, Math.min(100, (currentTime / safeDuration) * 100));

  const timeAt = (clientX: number): number => {
    const rect = trackRef.current?.getBoundingClientRect();
    if (!rect || rect.width <= 0) return 0;
    const ratio = (clientX - rect.left) / rect.width;
    return Math.max(0, Math.min(safeDuration, ratio * safeDuration));
  };

  const onTrackPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (disabled || event.button !== 0) return;
    const time = timeAt(event.clientX);
    trackRef.current?.setPointerCapture(event.pointerId);
    dragRef.current = {
      mode: "create",
      index: -1,
      originX: event.clientX,
      startTime: time,
      origStart: time,
      origEnd: time,
      pointerId: event.pointerId,
    };
    draftRef.current = { start: time, end: time };
    setDraft(draftRef.current);
    previewRef.current = null;
    setPreview(null);
  };

  const onBlockPointerDown = (event: ReactPointerEvent<HTMLDivElement>, index: number) => {
    event.stopPropagation();
    if (disabled || event.button !== 0) return;
    const sequence = shown[index];
    if (!sequence) return;
    onSelect(index);
    trackRef.current?.setPointerCapture(event.pointerId);
    dragRef.current = {
      mode: "move",
      index,
      originX: event.clientX,
      startTime: timeAt(event.clientX),
      origStart: sequence.start,
      origEnd: sequence.end,
      pointerId: event.pointerId,
    };
    previewRef.current = shown.map((item) => ({ ...item }));
    setPreview(previewRef.current);
  };

  const onHandlePointerDown = (
    event: ReactPointerEvent<HTMLSpanElement>,
    index: number,
    side: "start" | "end",
  ) => {
    event.stopPropagation();
    if (disabled || event.button !== 0) return;
    const sequence = shown[index];
    if (!sequence) return;
    onSelect(index);
    trackRef.current?.setPointerCapture(event.pointerId);
    dragRef.current = {
      mode: side === "start" ? "resize-start" : "resize-end",
      index,
      originX: event.clientX,
      startTime: timeAt(event.clientX),
      origStart: sequence.start,
      origEnd: sequence.end,
      pointerId: event.pointerId,
    };
    previewRef.current = shown.map((item) => ({ ...item }));
    setPreview(previewRef.current);
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const time = timeAt(event.clientX);
    if (drag.mode === "create") {
      const nextDraft = {
        start: Math.min(drag.startTime, time),
        end: Math.max(drag.startTime, time),
      };
      draftRef.current = nextDraft;
      setDraft(nextDraft);
      return;
    }
    const base = previewRef.current ?? sequences;
    const current = base[drag.index];
    if (!current) return;
    const rounded = Math.round(time * 100) / 100;
    const next = base.map((item) => ({ ...item }));
    if (drag.mode === "move") {
      const length = drag.origEnd - drag.origStart;
      const start = Math.max(
        0,
        Math.min(safeDuration - length, rounded - (drag.startTime - drag.origStart)),
      );
      next[drag.index] = {
        start: Math.round(start * 100) / 100,
        end: Math.round((start + length) * 100) / 100,
      };
    } else if (drag.mode === "resize-start") {
      const start = Math.max(0, Math.min(current.end - 0.4, rounded));
      next[drag.index] = { start: Math.round(start * 100) / 100, end: current.end };
    } else {
      const end = Math.min(safeDuration, Math.max(current.start + 0.4, rounded));
      next[drag.index] = { start: current.start, end: Math.round(end * 100) / 100 };
    }
    previewRef.current = next;
    setPreview(next);
  };

  const finishDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    dragRef.current = null;
    try {
      trackRef.current?.releasePointerCapture(event.pointerId);
    } catch {
      /* pointer capture may already be released */
    }
    if (drag.mode === "create") {
      const range = draftRef.current;
      draftRef.current = null;
      setDraft(null);
      const moved = Math.abs(event.clientX - drag.originX);
      if (!range || moved < 4 || range.end - range.start < 0.4) {
        onSeek(timeAt(event.clientX));
        return;
      }
      const existed = sequences.length === 0;
      const next = normalizeLyricSequences([...sequences, range], safeDuration);
      onChange(next);
      if (existed) {
        onSelect(next.length ? 0 : null);
      } else {
        const index = next.findIndex(
          (item) =>
            Math.abs(item.start - range.start) < 0.06 &&
            Math.abs(item.end - range.end) < 0.06,
        );
        onSelect(index >= 0 ? index : null);
      }
      return;
    }
    const next = normalizeLyricSequences(previewRef.current ?? sequences, safeDuration);
    previewRef.current = null;
    setPreview(null);
    onChange(next);
    onSelect(next.length === 0 ? null : Math.min(drag.index, next.length - 1));
  };

  const cancelDrag = () => {
    dragRef.current = null;
    draftRef.current = null;
    previewRef.current = null;
    setDraft(null);
    setPreview(null);
  };

  const step = TICK_STEPS.find((value) => safeDuration / value <= 9) ?? 600;
  const ticks: number[] = [];
  for (let value = 0; value <= safeDuration + 0.001; value += step) {
    ticks.push(Math.min(value, safeDuration));
  }
  const selectedSequence =
    selected !== null && selected >= 0 && selected < sequences.length
      ? sequences[selected]
      : null;

  return (
    <div className="select-none">
      <div
        ref={trackRef}
        onPointerDown={onTrackPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={finishDrag}
        onPointerCancel={cancelDrag}
        className={cn(
          "relative h-24 w-full touch-none overflow-hidden rounded-xl border border-line bg-ink/60",
          disabled ? "cursor-default opacity-70" : "cursor-crosshair",
        )}
      >
        <svg
          viewBox={`0 0 ${width} 100`}
          preserveAspectRatio="none"
          className="pointer-events-none absolute inset-0 h-full w-full"
          aria-hidden
        >
          {Array.from({ length: width }).map((_, index) => {
            const peak = peaks[index] ?? 0;
            const height = Math.max(1.5, peak * 88);
            return (
              <rect
                key={index}
                x={index + 0.18}
                y={100 - height}
                width={0.64}
                height={height}
                fill="currentColor"
                className="text-white/25"
              />
            );
          })}
        </svg>

        {shown.map((sequence, index) => {
          const left = (sequence.start / safeDuration) * 100;
          const blockWidth = Math.max(0.4, ((sequence.end - sequence.start) / safeDuration) * 100);
          const active = selected === index;
          return (
            <div
              key={`${index}-${sequence.start}`}
              onPointerDown={(event) => onBlockPointerDown(event, index)}
              style={{ left: `${left}%`, width: `${blockWidth}%` }}
              className={cn(
                "absolute inset-y-0 touch-none",
                disabled ? "" : "cursor-grab active:cursor-grabbing",
                active
                  ? "bg-amber/25 shadow-[inset_0_0_0_1px_rgba(247,181,65,0.75)]"
                  : "bg-amber/10 shadow-[inset_0_0_0_1px_rgba(247,181,65,0.35)]",
              )}
              title={`${clock(sequence.start)} → ${clock(sequence.end)}`}
            >
              <span className="mono-num pointer-events-none absolute left-1.5 top-1 text-[9px] text-amber/90">
                {index + 1}
              </span>
              <span
                onPointerDown={(event) => onHandlePointerDown(event, index, "start")}
                className={cn(
                  "absolute inset-y-0 left-0 w-2.5 -translate-x-1/2 touch-none rounded-full border border-ink bg-amber transition-opacity",
                  disabled ? "opacity-40" : "cursor-ew-resize",
                )}
              />
              <span
                onPointerDown={(event) => onHandlePointerDown(event, index, "end")}
                className={cn(
                  "absolute inset-y-0 right-0 w-2.5 translate-x-1/2 touch-none rounded-full border border-ink bg-amber transition-opacity",
                  disabled ? "opacity-40" : "cursor-ew-resize",
                )}
              />
            </div>
          );
        })}

        {draft && draft.end > draft.start ? (
          <div
            className="pointer-events-none absolute inset-y-0 bg-amber/15 shadow-[inset_0_0_0_1px_rgba(247,181,65,0.65)]"
            style={{
              left: `${(draft.start / safeDuration) * 100}%`,
              width: `${Math.max(0.4, ((draft.end - draft.start) / safeDuration) * 100)}%`,
            }}
          />
        ) : null}

        {shown.length === 0 && !draft ? (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <span className="rounded-full border border-white/10 bg-ink/70 px-2.5 py-1 text-[10px] text-text/70 backdrop-blur">
              {t("lyric.video.wholeTrack")}
            </span>
          </div>
        ) : null}

        <div
          className="pointer-events-none absolute inset-y-0 w-px bg-white/85"
          style={{ left: `${playhead}%` }}
        />
      </div>

      <div className="relative mt-1 h-4">
        {ticks.map((tick, index) => {
          const left = (tick / safeDuration) * 100;
          const first = index === 0;
          const last = index === ticks.length - 1;
          return (
            <span
              key={tick}
              className={cn(
                "mono-num absolute top-0 text-[9px] text-dim",
                first ? "" : last ? "-translate-x-full" : "-translate-x-1/2",
              )}
              style={{ left: `${left}%` }}
            >
              {clock(tick)}
            </span>
          );
        })}
      </div>

      {lines.length > 0 ? (
        <div className="relative mt-1 h-9 w-full overflow-hidden rounded-lg border border-line-soft bg-ink/40">
          {lines.map((line, index) => {
            const left = Math.max(0, Math.min(100, (line.start / safeDuration) * 100));
            const lineWidth = Math.max(
              0.8,
              Math.min(100 - left, ((line.end - line.start) / safeDuration) * 100),
            );
            const active = currentTime >= line.start && currentTime < line.end;
            const kept =
              sequences.length === 0 ||
              sequences.some((seq) => line.end > seq.start && line.start < seq.end);
            return (
              <button
                key={`${index}-${line.start}`}
                type="button"
                onClick={() => onSeek(line.start)}
                title={`${line.text} — ${clock(line.start)} → ${clock(line.end)}`}
                style={{ left: `${left}%`, width: `${lineWidth}%` }}
                className={cn(
                  "absolute inset-y-1 overflow-hidden rounded px-1 text-left text-[9px] leading-none transition-colors",
                  active
                    ? "bg-white/20 text-text"
                    : kept
                      ? "bg-amber/10 text-muted hover:bg-amber/20 hover:text-text"
                      : "bg-ink/70 text-dim/50 hover:text-dim",
                )}
              >
                <span className="block truncate">{line.text}</span>
              </button>
            );
          })}
          <div
            className="pointer-events-none absolute inset-y-0 w-px bg-white/70"
            style={{ left: `${playhead}%` }}
          />
        </div>
      ) : null}

      {selectedSequence ? (
        <p className="mono-num mt-2 text-[10px] text-dim">
          {t("lyric.video.selectedSequence")} {selected! + 1} · {clock(selectedSequence.start)} →{" "}
          {clock(selectedSequence.end)}
        </p>
      ) : null}
    </div>
  );
}
