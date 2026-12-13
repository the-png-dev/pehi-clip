import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Plus, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorBox, PageHeader } from "../components/PageHeader";
import { StatusPill } from "../components/StatusPill";
import { buttonVariants } from "../components/ui/button";
import { Skeleton } from "../components/ui/progress";
import { useI18n } from "../i18n";
import { api } from "../lib/api";
import { cn } from "../lib/cn";
import { compactDuration, duration, relativeDate } from "../lib/format";

const WAVE = Array.from({ length: 72 }, (_, index) => {
  const base = 18 + Math.abs(Math.sin(index * 1.31)) * 62;
  return Math.round(base * (index % 7 === 0 ? 0.55 : 1));
});

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="flex flex-col justify-between bg-panel p-5">
      <span className="text-[10px] font-semibold uppercase tracking-[0.16em] text-dim">
        {label}
      </span>
      <div className="mt-4">
        <span className="mono-num text-[28px] font-medium leading-none text-text">{value}</span>
        {hint ? <span className="ml-2 text-[11px] text-dim">{hint}</span> : null}
      </div>
    </div>
  );
}

export default function Dashboard() {
  const { t } = useI18n();
  const query = useQuery({ queryKey: ["projects"], queryFn: api.projects });

  if (query.isPending) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-64 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  if (query.isError) {
    return <ErrorBox message={(query.error as Error).message} />;
  }

  const { projects, stats } = query.data;
  const ready = projects.filter((project) => project.status === "ready").length;

  return (
    <div className="space-y-10">
      <PageHeader
        eyebrow={t("dashboard.eyebrow")}
        title={
          <>
            {t("dashboard.titleA")}
            <br />
            <em className="text-amber">{t("dashboard.titleEm")}</em>{t("dashboard.titleB")}
          </>
        }
        subtitle={t("dashboard.subtitle")}
        actions={
          <Link to="/new" className={buttonVariants({ variant: "primary", size: "lg" })}>
            <Plus size={15} /> {t("dashboard.newProject")}
          </Link>
        }
      />

      <section className="grid gap-5 lg:grid-cols-[1.6fr_1fr]">
        <div className="panel relative overflow-hidden p-0">
          <div className="relative p-7 sm:p-9">
            <div className="flex items-center gap-2 text-[11px] text-muted">
              <Sparkles size={13} className="text-amber" />
              {t("dashboard.analysis")}
            </div>
            <p className="mt-5 max-w-md font-display text-[27px] leading-[1.22] text-text sm:text-[30px]">
              {t("dashboard.heroTitle")}
            </p>
            <p className="mt-4 max-w-sm text-[12.5px] leading-relaxed text-dim">
              {t("dashboard.heroBody")}
            </p>
          </div>
          <div className="flex h-20 items-end gap-[3px] px-7 pb-6 opacity-60 sm:px-9" aria-hidden>
            {WAVE.map((height, index) => (
              <span
                key={index}
                className={cn(
                  "w-full rounded-sm",
                  index % 9 === 3 ? "bg-amber/80" : "bg-white/15",
                )}
                style={{ height: `${height}%` }}
              />
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-px overflow-hidden rounded-[18px] border border-line-soft bg-line-soft">
          <Stat
            label={t("dashboard.stat.projects")}
            value={String(stats.projects)}
            hint={t("dashboard.stat.projectsHint", { n: ready })}
          />
          <Stat
            label={t("dashboard.stat.analyzed")}
            value={compactDuration(stats.total_duration)}
          />
          <Stat
            label={t("dashboard.stat.moments")}
            value={String(stats.moments)}
            hint={t("dashboard.stat.momentsHint")}
          />
          <Stat
            label={t("dashboard.stat.clips")}
            value={String(stats.clips_ready)}
            hint={
              stats.clips > stats.clips_ready
                ? t("dashboard.stat.clipsHintOf", { n: stats.clips })
                : t("dashboard.stat.clipsHintReady")
            }
          />
        </div>
      </section>

      <section>
        <div className="flex items-end justify-between gap-4">
          <div>
            <h2 className="font-display text-[26px] leading-none">{t("dashboard.recent")}</h2>
            <p className="mt-2 text-[11px] text-dim">
              {stats.processing > 0
                ? stats.processing > 1
                  ? t("dashboard.processingMany", { n: stats.processing })
                  : t("dashboard.processingOne", { n: stats.processing })
                : t("dashboard.idle")}
            </p>
          </div>
          <span className="eyebrow">{t("dashboard.total", { n: stats.projects })}</span>
        </div>

        <div className="mt-4">
          {projects.length === 0 ? (
            <EmptyState
              icon={<Plus size={18} />}
              title={t("dashboard.empty.title")}
              description={t("dashboard.empty.body")}
              action={
                <Link to="/new" className={buttonVariants({ variant: "primary" })}>
                  {t("dashboard.empty.action")}
                </Link>
              }
            />
          ) : (
            <ul className="space-y-2">
              {projects.map((project) => (
                <li key={project.id}>
                  <Link
                    to={`/p/${project.id}`}
                    className="group panel flex items-center gap-4 p-3 transition-all duration-200 hover:border-line hover:bg-raised/60"
                  >
                    <div className="h-14 w-24 shrink-0 overflow-hidden rounded-lg border border-line-soft bg-ink">
                      {project.poster_url ? (
                        <img
                          src={project.poster_url}
                          alt=""
                          loading="lazy"
                          className="h-full w-full object-cover opacity-90 transition-opacity group-hover:opacity-100"
                        />
                      ) : (
                        <div className="grid h-full w-full place-items-center text-[10px] text-dim">
                          {t("dashboard.videoFallback")}
                        </div>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="truncate text-[14px] font-medium text-text">
                          {project.title}
                        </h3>
                        <StatusPill status={project.status} />
                      </div>
                      <p className="mono-num mt-1 text-[10.5px] text-dim">
                        {project.duration ? duration(project.duration) : "—"} ·{" "}
                        {project.duration_clock || "00:00:00"} · {project.language || "fr"} ·{" "}
                        {relativeDate(project.created_at)}
                      </p>
                    </div>
                    <div className="hidden items-center gap-5 sm:flex">
                      <div className="text-right">
                        <p className="mono-num text-[13px] text-text">
                          {project.moments_count ?? 0}
                        </p>
                        <p className="text-[9px] uppercase tracking-wider text-dim">
                          {t("dashboard.momentsLabel")}
                        </p>
                      </div>
                      <div className="text-right">
                        <p className="mono-num text-[13px] text-text">
                          {project.clips_ready ?? 0}
                          <span className="text-dim">/{project.clips_count ?? 0}</span>
                        </p>
                        <p className="text-[9px] uppercase tracking-wider text-dim">
                          {t("dashboard.clipsLabel")}
                        </p>
                      </div>
                    </div>
                    <ArrowRight
                      size={16}
                      className="shrink-0 text-dim transition-transform group-hover:translate-x-0.5 group-hover:text-muted"
                    />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </div>
  );
}
