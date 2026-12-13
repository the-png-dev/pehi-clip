import { Loader2, Play, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "../i18n";
import type { Moment } from "../lib/api";
import { clock } from "../lib/format";
import { Dialog } from "./ui/dialog";

export function SegmentPlayer({
  moment,
  src,
  onClose,
}: {
  moment: Moment | null;
  src: string;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const videoRef = useRef<HTMLVideoElement>(null);
  const [ready, setReady] = useState(false);
  const [blocked, setBlocked] = useState(false);

  const seekToStart = useCallback(() => {
    const video = videoRef.current;
    if (!moment || !video) return;
    // On ne peut pas positionner `currentTime` avant `loadedmetadata` :
    // le navigateur remettrait la lecture à zéro.
    if (video.readyState < 1) return;
    const target = Math.max(0, Math.min(moment.start_time, (video.duration || moment.end_time) - 0.1));
    if (Math.abs(video.currentTime - target) > 0.2) {
      video.currentTime = target;
    }
    const playing = video.play();
    if (playing) {
      playing.then(() => setBlocked(false)).catch(() => setBlocked(true));
    }
  }, [moment]);

  useEffect(() => {
    if (!moment) return;
    setReady(false);
    setBlocked(false);
    if (videoRef.current && videoRef.current.readyState >= 1) {
      seekToStart();
    }
  }, [moment, seekToStart]);

  const replay = () => {
    const video = videoRef.current;
    if (!video || !moment) return;
    video.currentTime = moment.start_time;
    void video.play().catch(() => setBlocked(true));
  };

  return (
    <Dialog
      open={Boolean(moment)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      wide
      title={moment?.title ?? t("player.title")}
      description={
        moment
          ? `${clock(moment.start_time)} → ${clock(moment.end_time)} · ${Math.round(moment.duration)} s`
          : undefined
      }
    >
      {moment ? (
        <>
          <div className="relative overflow-hidden rounded-xl border border-line bg-ink">
            <video
              ref={videoRef}
              src={src}
              controls
              playsInline
              preload="metadata"
              className="aspect-video w-full bg-ink"
              onLoadedMetadata={() => {
                setReady(true);
                seekToStart();
              }}
              onPlay={(event) => {
                const video = event.currentTarget;
                // Après la pause de fin, « play » repart du début du passage.
                if (video.currentTime >= moment.end_time - 0.08) {
                  video.currentTime = moment.start_time;
                }
                setBlocked(false);
              }}
              onTimeUpdate={(event) => {
                if (event.currentTarget.currentTime >= moment.end_time - 0.05) {
                  event.currentTarget.pause();
                }
              }}
            />
            {!ready ? (
              <div className="pointer-events-none absolute inset-0 grid place-items-center bg-ink/50">
                <Loader2 size={22} className="animate-spin text-amber" />
              </div>
            ) : null}
            {blocked && ready ? (
              <button
                type="button"
                onClick={replay}
                className="absolute inset-0 grid place-items-center bg-ink/55 backdrop-blur-[2px]"
              >
                <span className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-ink/80 px-4 py-2 text-[12px] text-text">
                  <Play size={13} /> {t("player.playAt", { time: clock(moment.start_time) })}
                </span>
              </button>
            ) : null}
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={replay}
              className="inline-flex h-9 items-center gap-2 rounded-full border border-line bg-raised px-4 text-xs text-text transition-colors hover:border-dim"
            >
              <RotateCcw size={13} /> {t("player.restart")}
            </button>
            <span className="inline-flex items-center gap-1.5 text-[11px] text-dim">
              <Play size={12} />{" "}
              {t("player.limited", {
                start: clock(moment.start_time),
                end: clock(moment.end_time),
              })}
            </span>
          </div>
        </>
      ) : null}
    </Dialog>
  );
}
