import { useEffect, useRef, useState } from "react";

import { useI18n } from "../i18n";
import { cn } from "../lib/cn";
import { clock, duration } from "../lib/format";

type Handle = "start" | "end";

export function TrimBar({
  total,
  start,
  end,
  maxDuration,
  onChange,
}: {
  total: number;
  start: number;
  end: number;
  maxDuration: number;
  onChange: (start: number, end: number) => void;
}) {
  const { t } = useI18n();
  const trackRef = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState<Handle | null>(null);
  const tooLong = end - start > maxDuration + 0.01;

  useEffect(() => {
    if (!dragging) return;

    const move = (event: PointerEvent) => {
      const rect = trackRef.current?.getBoundingClientRect();
      if (!rect || total <= 0) return;
      const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
      const value = ratio * total;
      if (dragging === "start") {
        onChange(Math.min(value, end - 1), end);
      } else {
        onChange(start, Math.max(value, start + 1));
      }
    };
    const stop = () => setDragging(null);

    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
    };
  }, [dragging, total, start, end, onChange]);

  const left = total > 0 ? (start / total) * 100 : 0;
  const width = total > 0 ? ((end - start) / total) * 100 : 0;
  const ticks = total > 0 ? Math.min(24, Math.max(6, Math.round(total / 30))) : 0;

  return (
    <div className="select-none">
      <div
        ref={trackRef}
        className="relative h-16 touch-none rounded-xl border border-line bg-ink/80"
      >
        <div className="absolute inset-0 flex items-stretch gap-px px-px py-3">
          {Array.from({ length: ticks }).map((_, index) => (
            <span
              key={index}
              className="flex-1 rounded-sm bg-white/[0.045]"
              style={{ height: `${30 + ((index * 37) % 55)}%`, alignSelf: "center" }}
            />
          ))}
        </div>

        <div
          className={cn(
            "absolute inset-y-0 border-y-2 transition-colors",
            tooLong ? "border-coral bg-coral/10" : "border-amber bg-amber/10",
          )}
          style={{ left: `${left}%`, width: `${width}%` }}
        />

        {(["start", "end"] as const).map((handle) => (
          <button
            key={handle}
            type="button"
            aria-label={handle === "start" ? t("trim.startAria") : t("trim.endAria")}
            onPointerDown={(event) => {
              event.preventDefault();
              setDragging(handle);
            }}
            className={cn(
              "absolute top-1/2 flex h-12 w-5 -translate-x-1/2 -translate-y-1/2 cursor-ew-resize items-center justify-center rounded-md border bg-raised shadow-lg transition-colors focus-visible:outline-none",
              dragging === handle
                ? "border-amber text-amber"
                : "border-line text-muted hover:border-dim hover:text-text",
            )}
            style={{ left: `${handle === "start" ? left : left + width}%` }}
          >
            <span className="h-5 w-px bg-current" />
          </button>
        ))}
      </div>

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex gap-5">
          <span className="text-dim">
            {t("trim.start")} <span className="mono-num ml-1 text-text">{clock(start)}</span>
          </span>
          <span className="text-dim">
            {t("trim.end")} <span className="mono-num ml-1 text-text">{clock(end)}</span>
          </span>
        </div>
        <span className={cn("mono-num", tooLong ? "text-coral" : "text-dim")}>
          {duration(end - start)} {tooLong ? `> ${duration(maxDuration)}` : ""}
        </span>
      </div>
    </div>
  );
}
