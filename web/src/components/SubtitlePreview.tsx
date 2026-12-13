import { Fragment, useEffect, useMemo, useState, type CSSProperties } from "react";

import { useI18n } from "../i18n";
import { cn } from "../lib/cn";

function withAlpha(color: string, alpha: string) {
  const cleaned = color.replace("#", "");
  return cleaned.length === 6 ? `#${cleaned}${alpha}` : color;
}

export function SubtitlePreview({
  animation,
  highlight,
  position,
  uppercase,
  size,
  primary,
  active,
  halo,
  outline,
  bold,
  className,
}: {
  animation: string;
  highlight: string;
  position: string;
  uppercase: boolean;
  size: number;
  primary: string;
  active: string;
  halo: string;
  outline: string;
  bold: boolean;
  className?: string;
}) {
  const { t, locale } = useI18n();
  const words = useMemo(() => {
    const sample = t("subtitle.sample");
    return (uppercase ? sample.toUpperCase() : sample).split(" ");
  }, [uppercase, t, locale]);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    setIndex(0);
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;
    const step = animation === "karaoke" ? 820 : 760;
    const timer = window.setInterval(
      () => setIndex((current) => (current + 1) % words.length),
      step,
    );
    return () => window.clearInterval(timer);
  }, [animation, words.length]);

  const fontPx = Math.max(12, Math.round(size * 0.23));
  const alignment =
    position === "top"
      ? "items-start pt-[16%]"
      : position === "middle"
        ? "items-center"
        : "items-end pb-[19%]";
  const karaoke = animation === "karaoke";

  return (
    <div
      className={cn(
        "relative isolate overflow-hidden rounded-xl border border-line bg-ink",
        className,
      )}
    >
      <div
        aria-hidden
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(120% 80% at 50% 30%, #2a2a36 0%, #14141a 45%, #08080a 100%)",
        }}
      />
      <span className="absolute left-2.5 top-2 rounded-full border border-white/10 bg-black/35 px-2 py-0.5 text-[8.5px] font-semibold uppercase tracking-[0.16em] text-white/55 backdrop-blur">
        {t("subtitle.preview")}
      </span>

      <div className={cn("relative flex h-full w-full px-4 text-center", alignment)}>
        <p
          className="w-full leading-[1.08] tracking-tight"
          style={{
            color: primary,
            fontSize: `${fontPx}px`,
            fontWeight: bold ? 800 : 650,
            fontFamily: '"Inter", system-ui, sans-serif',
            textShadow: `0 2px 6px ${withAlpha(outline, "b3")}`,
          }}
        >
          {words.map((word, wordIndex) => {
            const isActive = wordIndex === index;
            const isPast = karaoke && wordIndex < index;
            const animated = isActive && animation !== "none" && !karaoke;
            const style: CSSProperties = {};

            if (isPast) {
              style.color = active;
            } else if (isActive) {
              if (highlight !== "none") style.color = active;
              if (highlight === "halo") {
                style.textShadow = [
                  "0.085em 0 0",
                  "-0.085em 0 0",
                  "0 0.085em 0",
                  "0 -0.085em 0",
                  "0.06em 0.06em 0",
                  "-0.06em -0.06em 0",
                  "0.06em -0.06em 0",
                  "-0.06em 0.06em 0",
                ]
                  .map((offset) => `${offset} ${halo}`)
                  .concat(`0 0 12px ${withAlpha(halo, "99")}`)
                  .join(", ");
              }
              if (highlight === "underline") {
                style.textDecoration = "underline";
                style.textDecorationColor = active;
                style.textDecorationThickness = "0.12em";
                style.textUnderlineOffset = "0.16em";
              }
              if (karaoke && highlight !== "none") {
                style.backgroundImage = `linear-gradient(90deg, ${active} 50%, ${primary} 50%)`;
                style.backgroundSize = "200% 100%";
                style.backgroundPosition = "100% 0";
                style.WebkitBackgroundClip = "text";
                style.backgroundClip = "text";
                style.color = "transparent";
              }
            }

            return (
              <Fragment key={`slot-${wordIndex}`}>
                <span
                  key={isActive ? `active-${index}` : `word-${wordIndex}`}
                  className={cn(
                    "inline-block",
                    animated && `caption-${animation}`,
                    isActive && karaoke && highlight !== "none" && "caption-karaoke",
                  )}
                  style={style}
                >
                  {word}
                </span>
                {wordIndex < words.length - 1 ? " " : ""}
              </Fragment>
            );
          })}
        </p>
      </div>

      <div className="absolute inset-x-0 bottom-0 h-1 bg-white/5">
        <div
          className="h-full transition-[width] duration-700 ease-out"
          style={{ background: active, width: `${((index + 1) / words.length) * 100}%` }}
        />
      </div>
    </div>
  );
}
