import { ArrowUpRight, Check, Loader2, Play } from "lucide-react";

import { useI18n } from "../i18n";
import type { Moment } from "../lib/api";
import { cn } from "../lib/cn";
import { duration } from "../lib/format";
import { CategoryBadge } from "./CategoryBadge";
import { ScoreRing } from "./ScoreRing";
import { Button } from "./ui/button";

export function MomentCard({
  moment,
  onPreview,
  onToggle,
  onMount,
  creating,
}: {
  moment: Moment;
  onPreview: (moment: Moment) => void;
  onToggle: (moment: Moment) => void;
  onMount: (moment: Moment) => void;
  creating: boolean;
}) {
  const { t } = useI18n();
  return (
    <article
      className={cn(
        "group panel overflow-hidden transition-all duration-300 hover:-translate-y-0.5 hover:border-line",
        moment.selected ? "" : "opacity-60",
      )}
    >
      <div className="flex flex-col sm:flex-row">
        <div className="relative aspect-[16/9] w-full shrink-0 overflow-hidden bg-ink sm:aspect-auto sm:w-40">
          {moment.poster_url ? (
            <img
              src={moment.poster_url}
              alt=""
              loading="lazy"
              className="h-full w-full object-cover transition-transform duration-700 group-hover:scale-[1.04]"
            />
          ) : (
            <div className="h-full w-full bg-[radial-gradient(circle_at_30%_30%,#1d1d22,transparent_70%)]" />
          )}
          <div className="absolute inset-0 bg-gradient-to-t from-ink/85 via-ink/10 to-transparent" />
          <button
            type="button"
            onClick={() => onPreview(moment)}
            aria-label={t("moment.listenAria", { title: moment.title })}
            className="group/poster absolute inset-0 z-10 transition-colors hover:bg-ink/20"
          >
            <span className="absolute bottom-2 left-2.5 grid h-8 w-8 place-items-center rounded-full border border-white/15 bg-ink/70 text-text backdrop-blur transition-transform group-hover/poster:scale-110">
              <Play size={12} className="translate-x-px" />
            </span>
          </button>
          <div className="pointer-events-none absolute left-2.5 top-2.5 z-20">
            <CategoryBadge category={moment.category} />
          </div>
          <div className="pointer-events-none absolute bottom-2 right-2.5 z-20">
            <ScoreRing score={moment.score} size={42} stroke={3} />
          </div>
        </div>

        <div className="flex min-w-0 flex-1 flex-col gap-2.5 p-4">
          <div className="flex items-start justify-between gap-3">
            <h3 className="font-display text-[22px] leading-[1.15] text-text">{moment.title}</h3>
            <button
              type="button"
              onClick={() => onToggle(moment)}
              aria-label={moment.selected ? t("moment.unkeepAria") : t("moment.keepAria")}
              className={cn(
                "mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full border transition-colors",
                moment.selected
                  ? "border-amber/40 bg-amber/15 text-amber"
                  : "border-line text-dim hover:border-dim",
              )}
            >
              <Check size={13} />
            </button>
          </div>

          <p className="mono-num -mt-1 text-[10px] text-dim">
            {moment.start_clock} → {moment.end_clock} · {duration(moment.duration)}
          </p>

          {moment.quote ? (
            <p className="line-clamp-3 text-[13px] leading-relaxed text-muted first-letter:uppercase">
              {t("quote.open")}
              {moment.quote}
              {t("quote.close")}
            </p>
          ) : null}

          {moment.justification ? (
            <p className="line-clamp-2 text-[11.5px] leading-relaxed text-dim">
              {moment.justification}
            </p>
          ) : null}

          <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
            <Button size="sm" variant="primary" onClick={() => onMount(moment)} disabled={creating}>
              {creating ? <Loader2 size={13} className="animate-spin" /> : <ArrowUpRight size={13} />}
              {t("moment.mount")}
            </Button>
            <Button size="sm" variant="ghost" onClick={() => onPreview(moment)}>
              {t("moment.listen")}
            </Button>
          </div>
        </div>
      </div>
    </article>
  );
}
