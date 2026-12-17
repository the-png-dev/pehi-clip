import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Clapperboard, Plus } from "lucide-react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorBox, PageHeader } from "../components/PageHeader";
import { StatusPill } from "../components/StatusPill";
import { buttonVariants } from "../components/ui/button";
import { Skeleton } from "../components/ui/progress";
import { useI18n } from "../i18n";
import { api } from "../lib/api";
import { duration as formatDuration, relativeDate } from "../lib/format";

export default function MotionPage() {
  const { t } = useI18n();
  const query = useQuery({ queryKey: ["motion-films"], queryFn: api.motionFilms });

  if (query.isPending) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-24 w-full max-w-xl" />
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <Skeleton className="h-72 w-full" />
          <Skeleton className="h-72 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      </div>
    );
  }

  if (query.isError) {
    return <ErrorBox message={(query.error as Error).message} />;
  }

  const films = query.data.films;

  return (
    <div className="space-y-9">
      <PageHeader
        className="motion-reveal"
        eyebrow={t("motion.eyebrow")}
        title={
          <>
            {t("motion.list.titleA")}
            <em className="text-amber">{t("motion.list.titleEm")}</em>
            {t("motion.list.titleB")}
          </>
        }
        subtitle={t("motion.list.subtitle")}
        actions={
          <Link
            to="/motion/new"
            className={buttonVariants({ variant: "primary", size: "lg" })}
          >
            <Plus size={15} /> {t("motion.list.new")}
          </Link>
        }
      />

      {films.length === 0 ? (
        <EmptyState
          icon={<Clapperboard size={18} />}
          title={t("motion.list.empty.title")}
          description={t("motion.list.empty.body")}
          action={
            <Link
              to="/motion/new"
              className={buttonVariants({ variant: "primary" })}
            >
              {t("motion.list.empty.action")}
            </Link>
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {films.map((film) => {
            const scenes = film.script?.scenes.length ?? 0;
            const length = film.total_duration || film.duration || film.duration_s;
            return (
              <Link
                key={film.id}
                to={`/motion/${film.id}`}
                className="group panel flex flex-col overflow-hidden transition-all duration-300 hover:-translate-y-0.5 hover:border-line hover:bg-raised/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber/60"
              >
                <div className="relative flex h-44 items-center justify-center overflow-hidden bg-ink">
                  {film.poster_url ? (
                    <img
                      src={film.poster_url}
                      alt=""
                      loading="lazy"
                      className="h-full w-full object-contain transition-transform duration-500 group-hover:scale-[1.02]"
                    />
                  ) : (
                    <span className="grid h-12 w-12 place-items-center rounded-full border border-line bg-raised/70 text-dim">
                      <Clapperboard size={18} />
                    </span>
                  )}
                  <span className="pointer-events-none absolute inset-x-0 top-0 h-12 bg-gradient-to-b from-ink/60 to-transparent" />
                  <span className="mono-num absolute left-3 top-3 rounded-full border border-white/10 bg-ink/70 px-2 py-0.5 text-[9.5px] uppercase tracking-[0.14em] text-text/80 backdrop-blur">
                    {film.format}
                  </span>
                  <span className="absolute right-3 top-3">
                    <StatusPill status={film.status} />
                  </span>
                </div>
                <div className="flex flex-1 flex-col p-4">
                  <h2 className="font-display text-[23px] leading-[1.08] tracking-[-0.01em] text-text">
                    {film.title}
                  </h2>
                  <p className="mt-1.5 line-clamp-2 text-[11.5px] leading-relaxed text-dim">
                    {film.script?.logline || film.brief}
                  </p>
                  <div className="mt-auto flex items-end justify-between gap-3 pt-4">
                    <div className="space-y-0.5">
                      <p className="mono-num text-[10.5px] text-muted">
                        {formatDuration(length)}
                        {scenes > 0 ? ` · ${t("motion.list.scenes", { n: scenes })}` : ""}
                      </p>
                      <p className="text-[10px] text-dim">
                        {t("motion.list.updated", { date: relativeDate(film.updated_at) })}
                      </p>
                    </div>
                    <span className="grid h-8 w-8 place-items-center rounded-full border border-line text-dim transition-colors group-hover:border-amber/40 group-hover:text-amber">
                      <ArrowUpRight size={14} />
                    </span>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
