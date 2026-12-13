import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Captions,
  Loader2,
  RefreshCw,
  Scissors,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { JobPanel } from "../components/JobPanel";
import { MomentCard } from "../components/MomentCard";
import { EmptyState, ErrorBox, PageHeader } from "../components/PageHeader";
import { SegmentPlayer } from "../components/SegmentPlayer";
import { StatusPill } from "../components/StatusPill";
import { Button } from "../components/ui/button";
import { Dialog } from "../components/ui/dialog";
import { Progress, Skeleton } from "../components/ui/progress";
import { api, type Clip, type Moment, type ProjectPayload } from "../lib/api";
import { cn } from "../lib/cn";
import {
  CATEGORY_LABELS,
  duration,
  relativeDate,
} from "../lib/format";

function ClipTile({ clip }: { clip: Clip }) {
  return (
    <div className="panel group flex items-center gap-3 p-3 transition-colors hover:border-line">
      <div className="h-16 w-11 shrink-0 overflow-hidden rounded-md border border-line-soft bg-ink">
        {clip.poster_url ? (
          <img src={clip.poster_url} alt="" className="h-full w-full object-cover" loading="lazy" />
        ) : (
          <div className="grid h-full w-full place-items-center text-[9px] text-dim">—</div>
        )}
      </div>
      <div className="min-w-0 flex-1">
        <p className="truncate text-[12.5px] font-medium text-text">{clip.title}</p>
        <div className="mt-1.5 flex items-center gap-2">
          <StatusPill status={clip.status} />
          <span className="mono-num text-[10px] text-dim">{duration(clip.duration)}</span>
        </div>
      </div>
    </div>
  );
}

export default function ProjectPage() {
  const { projectId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [preview, setPreview] = useState<Moment | null>(null);
  const [filter, setFilter] = useState("tous");
  const [transcriptOpen, setTranscriptOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const query = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => api.project(projectId),
    enabled: Boolean(projectId),
    refetchInterval: (state) => {
      const data = state.state.data as ProjectPayload | undefined;
      if (!data) return false;
      const active =
        data.project.status === "queued" ||
        data.project.status === "processing" ||
        data.job?.status === "running" ||
        data.job?.status === "queued";
      return active ? 1500 : false;
    },
  });

  const transcript = useQuery({
    queryKey: ["transcript", projectId],
    queryFn: () => api.transcript(projectId, 0, 600),
    enabled: transcriptOpen,
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
  };

  const toggle = useMutation({
    mutationFn: (moment: Moment) =>
      api.patchMoment(moment.id, { selected: !moment.selected }),
    onSuccess: invalidate,
  });

  const mount = useMutation({
    mutationFn: (moment: Moment) =>
      api.createClip(projectId, { moment_id: moment.id, auto_render: true }),
    onSuccess: ({ clip }) => navigate(`/p/${projectId}/clip/${clip.id}`),
  });

  const relaunch = useMutation({
    mutationFn: () => api.relaunchAnalysis(projectId),
    onSuccess: invalidate,
  });

  const remove = useMutation({
    mutationFn: () => api.deleteProject(projectId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      navigate("/");
    },
  });

  if (query.isPending) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-10 w-40" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (query.isError) {
    return (
      <div className="space-y-4">
        <ErrorBox message={(query.error as Error).message} />
        <Link to="/" className="text-[13px] text-muted underline-offset-4 hover:underline">
          Retour au tableau de bord
        </Link>
      </div>
    );
  }

  const { project, moments, clips, job } = query.data;
  const processing =
    project.status === "queued" ||
    project.status === "processing" ||
    job?.status === "running" ||
    job?.status === "queued";

  const categories = Array.from(
    moments.reduce<Map<string, number>>((accumulator, moment) => {
      accumulator.set(moment.category, (accumulator.get(moment.category) ?? 0) + 1);
      return accumulator;
    }, new Map()),
  );
  const visible = filter === "tous" ? moments : moments.filter((m) => m.category === filter);
  const average = moments.length
    ? Math.round(moments.reduce((sum, moment) => sum + moment.score, 0) / moments.length)
    : 0;
  const kept = moments.filter((moment) => moment.selected).length;
  const clipsReady = clips.filter((clip) => clip.status === "ready").length;

  return (
    <div className="space-y-7">
      <div>
        <Link
          to="/"
          className="mb-5 inline-flex items-center gap-1.5 text-[11px] text-dim transition-colors hover:text-muted"
        >
          <ArrowLeft size={12} /> Tous les projets
        </Link>
        <PageHeader
          eyebrow={`Projet · ${project.id}`}
          title={project.title}
          subtitle={
            <span className="mono-num flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-dim">
              <span>{project.duration ? duration(project.duration) : "—"}</span>
              <span>·</span>
              <span>
                {project.width}×{project.height}
              </span>
              <span>·</span>
              <span>{project.language || "fr"}</span>
              <span>·</span>
              <span>{relativeDate(project.created_at)}</span>
            </span>
          }
          actions={
            <>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setTranscriptOpen(true)}
                disabled={project.status !== "ready"}
              >
                <Captions size={13} /> Transcription
              </Button>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => relaunch.mutate()}
                disabled={processing || relaunch.isPending}
              >
                {relaunch.isPending ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : (
                  <RefreshCw size={13} />
                )}
                Relancer
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(true)}>
                <Trash2 size={13} />
              </Button>
            </>
          }
        />
      </div>

      {project.error || relaunch.isError || remove.isError ? (
        <ErrorBox
          message={
            project.error ||
            (relaunch.error as Error | null)?.message ||
            (remove.error as Error | null)?.message ||
            ""
          }
        />
      ) : null}

      {processing ? <JobPanel project={project} job={job} /> : null}

      {!processing && project.status === "failed" ? (
        <div className="panel p-6">
          <p className="eyebrow text-coral">Analyse interrompue</p>
          <h2 className="mt-2 font-display text-3xl">Le pipeline n'a pas abouti.</h2>
          <p className="mt-2 max-w-xl text-[13px] leading-relaxed text-muted">
            Vérifie la configuration de l'IA et l'espace disque dans les réglages, puis
            relance l'analyse. La transcription déjà calculée sera réutilisée.
          </p>
          <div className="mt-5 flex gap-2">
            <Button variant="primary" onClick={() => relaunch.mutate()}>
              <RefreshCw size={14} /> Relancer
            </Button>
            <Link
              to="/settings"
              className="inline-flex h-10 items-center rounded-full px-4 text-sm text-muted hover:text-text"
            >
              Ouvrir les réglages
            </Link>
          </div>
        </div>
      ) : null}

      {project.status === "ready" ? (
        <>
          <section className="grid grid-cols-2 gap-px overflow-hidden rounded-[18px] border border-line-soft bg-line-soft sm:grid-cols-4">
            {[
              ["Passages", String(moments.length)],
              ["Score moyen", `${average}`],
              ["Retenus", `${kept}/${moments.length}`],
              ["Clips prêts", `${clipsReady}/${clips.length}`],
            ].map(([label, value]) => (
              <div key={label} className="bg-panel px-5 py-4">
                <p className="text-[9.5px] font-semibold uppercase tracking-[0.16em] text-dim">
                  {label}
                </p>
                <p className="mono-num mt-2 text-xl text-text">{value}</p>
              </div>
            ))}
          </section>

          {mount.isError ? <ErrorBox message={(mount.error as Error).message} /> : null}

          <section>
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="font-display text-[27px] leading-none">Passages détectés</h2>
                <p className="mt-2 text-[11px] text-dim">
                  Classés du plus fort au plus faible. Décoche ce que tu ne veux pas monter.
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <button
                  type="button"
                  onClick={() => setFilter("tous")}
                  className={cn(
                    "rounded-full border px-3 py-1.5 text-[11px] transition-colors",
                    filter === "tous"
                      ? "border-amber/40 bg-amber/10 text-amber"
                      : "border-line text-dim hover:text-muted",
                  )}
                >
                  Tous <span className="mono-num opacity-60">{moments.length}</span>
                </button>
                {categories.map(([category, count]) => (
                  <button
                    key={category}
                    type="button"
                    onClick={() => setFilter(category)}
                    className={cn(
                      "rounded-full border px-3 py-1.5 text-[11px] transition-colors",
                      filter === category
                        ? "border-amber/40 bg-amber/10 text-amber"
                        : "border-line text-dim hover:text-muted",
                    )}
                  >
                    {CATEGORY_LABELS[category] ?? category}{" "}
                    <span className="mono-num opacity-60">{count}</span>
                  </button>
                ))}
              </div>
            </div>

            {moments.length === 0 ? (
              <div className="mt-5">
                <EmptyState
                  icon={<Scissors size={17} />}
                  title="Aucun passage retenu"
                  description="La transcriptions peut être trop courte, ou le fournisseur d'IA en mode hors-ligne. Essaie une vidéo plus longue, ou relance l'analyse."
                />
              </div>
            ) : (
              <div className="mt-5 grid gap-4 xl:grid-cols-2">
                {visible.map((moment) => (
                  <MomentCard
                    key={moment.id}
                    moment={moment}
                    onPreview={setPreview}
                    onToggle={(item) => toggle.mutate(item)}
                    onMount={(item) => mount.mutate(item)}
                    creating={mount.isPending && mount.variables?.id === moment.id}
                  />
                ))}
              </div>
            )}
          </section>

          {clips.length > 0 ? (
            <section>
              <div className="flex items-end justify-between gap-4">
                <h2 className="font-display text-[24px] leading-none">Clips de ce projet</h2>
                <span className="eyebrow">{clips.length}</span>
              </div>
              {job?.kind === "render" && (job.status === "running" || job.status === "queued") ? (
                <div className="mt-4">
                  <Progress value={job.progress} />
                  <p className="mt-2 text-[11px] text-dim">
                    {job.message || job.stage || "Rendu ffmpeg en cours"} — le clip apparaîtra
                    ici dès qu'il est prêt.
                  </p>
                </div>
              ) : null}
              <div className="mt-4 grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
                {clips.map((clip) => (
                  <Link key={clip.id} to={`/p/${projectId}/clip/${clip.id}`}>
                    <ClipTile clip={clip} />
                  </Link>
                ))}
              </div>
            </section>
          ) : null}
        </>
      ) : null}

      <SegmentPlayer
        moment={preview}
        src={project.video_url}
        onClose={() => setPreview(null)}
      />

      <Dialog
        open={transcriptOpen}
        onOpenChange={setTranscriptOpen}
        wide
        title="Transcription"
        description={`${transcript.data?.total ?? 0} segments horodatés — les timecodes servent d'ancrage aux coupes.`}
      >
        <div className="max-h-[55vh] space-y-2 overflow-y-auto pr-2">
          {transcript.isPending ? (
            <Skeleton className="h-24 w-full" />
          ) : transcript.isError ? (
            <ErrorBox message={(transcript.error as Error).message} />
          ) : (
            transcript.data?.segments.map((segment) => (
              <div
                key={segment.idx}
                className="grid grid-cols-[92px_1fr] gap-3 border-b border-line-soft pb-2 text-[12px]"
              >
                <span className="mono-num text-[10px] text-dim">
                  {segment.start_clock}
                  <br />
                  {segment.end_clock}
                </span>
                <p className="leading-relaxed text-muted">{segment.text}</p>
              </div>
            ))
          )}
        </div>
      </Dialog>

      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="Supprimer ce projet ?"
        description="La vidéo, les passages et les clips associés seront retirés du disque. La base garde une trace tant que tu ne vides pas les caches."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
            Annuler
          </Button>
          <Button
            variant="danger"
            onClick={() => remove.mutate()}
            disabled={remove.isPending}
          >
            {remove.isPending ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
            Supprimer
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
