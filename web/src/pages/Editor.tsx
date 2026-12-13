import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Download,
  Loader2,
  Play,
  Save,
  Trash2,
  Wand2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { CategoryBadge } from "../components/CategoryBadge";
import { ErrorBox, PageHeader } from "../components/PageHeader";
import { ScoreRing } from "../components/ScoreRing";
import { StatusPill } from "../components/StatusPill";
import { TrimBar } from "../components/TrimBar";
import { Button, buttonVariants } from "../components/ui/button";
import { Dialog } from "../components/ui/dialog";
import { Field, Input } from "../components/ui/input";
import { Progress, Skeleton } from "../components/ui/progress";
import { Segmented } from "../components/ui/segmented";
import { Select } from "../components/ui/select";
import { Switch } from "../components/ui/switch";
import { api, type Clip, type ClipPayload } from "../lib/api";
import { cn } from "../lib/cn";
import { clock, duration } from "../lib/format";

interface Draft {
  title: string;
  start: number;
  end: number;
  aspect: string;
  reframe: string;
  preset: string;
  hook: string;
  watermark: string;
  progressBar: boolean;
}

const PRESETS: Record<string, string> = {
  impact: "Impact — capitales, mot actif ambre",
  clean: "Net — bas de casse, vert d'eau",
  punch: "Punch — 2 mots, rouge corail",
};

const REFRAMES: Record<string, string> = {
  auto: "Auto — suit le visage",
  center: "Centré — crop fixe",
  blur: "Fond flou — image entière",
};

function fromClip(clip: Clip): Draft {
  return {
    title: clip.title,
    start: clip.start_time,
    end: clip.end_time,
    aspect: clip.aspect,
    reframe: clip.reframe,
    preset: clip.style.subtitle_preset ?? "impact",
    hook: clip.style.hook ?? clip.title,
    watermark: clip.style.watermark ?? "",
    progressBar: clip.style.progress_bar ?? true,
  };
}

function payload(draft: Draft) {
  return {
    title: draft.title,
    start_time: draft.start,
    end_time: draft.end,
    aspect: draft.aspect,
    reframe: draft.reframe,
    style: {
      subtitle_preset: draft.preset,
      hook: draft.hook,
      watermark: draft.watermark,
      progress_bar: draft.progressBar,
    },
  };
}

export default function Editor() {
  const { projectId = "", clipId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const videoRef = useRef<HTMLVideoElement>(null);
  const [state, setState] = useState<{ clipId: string; draft: Draft } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [saved, setSaved] = useState(false);

  const query = useQuery({
    queryKey: ["clip", clipId],
    queryFn: () => api.clip(clipId),
    enabled: Boolean(clipId),
    refetchInterval: (current) => {
      const data = current.state.data as ClipPayload | undefined;
      return data && (data.clip.status === "queued" || data.clip.status === "rendering")
        ? 1200
        : false;
    },
  });

  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });

  useEffect(() => {
    if (query.data && state?.clipId !== clipId) {
      setState({ clipId, draft: fromClip(query.data.clip) });
      setSaved(false);
    }
  }, [query.data, clipId, state?.clipId]);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["clip", clipId] });
    void queryClient.invalidateQueries({ queryKey: ["project", projectId] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
  };

  const save = useMutation({
    mutationFn: (draft: Draft) => api.patchClip(clipId, payload(draft)),
    onSuccess: () => {
      setSaved(true);
      invalidate();
    },
  });

  const render = useMutation({
    mutationFn: async (draft: Draft) => {
      await api.patchClip(clipId, payload(draft));
      return api.renderClip(clipId);
    },
    onSuccess: () => {
      setSaved(false);
      invalidate();
    },
  });

  const remove = useMutation({
    mutationFn: () => api.deleteClip(clipId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/p/${projectId}`);
    },
  });

  if (query.isPending || !settings.data) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-10 w-52" />
        <div className="grid gap-5 lg:grid-cols-[1.4fr_1fr]">
          <Skeleton className="aspect-video w-full" />
          <Skeleton className="h-96 w-full" />
        </div>
      </div>
    );
  }

  if (query.isError || !query.data) {
    return <ErrorBox message={(query.error as Error)?.message ?? "Clip introuvable"} />;
  }

  const data = query.data;
  const { clip, project, subtitles } = data;
  const draft = state?.draft ?? fromClip(clip);
  const update = (patch: Partial<Draft>) =>
    setState((previous) =>
      previous ? { ...previous, draft: { ...previous.draft, ...patch } } : previous,
    );

  const activeJob =
    data.job && data.job.clip_id === clipId && (data.job.status === "running" || data.job.status === "queued")
      ? data.job
      : null;
  const rendering = clip.status === "rendering" || clip.status === "queued";
  const ready = clip.status === "ready" && Boolean(clip.output_url);
  const tooShort = draft.end - draft.start < 1;
  const tooLong = draft.end - draft.start > (settings.data?.clip_max_s ?? 90) + 5;
  const dirty =
    state !== null && JSON.stringify(payload(draft)) !== JSON.stringify(payload(fromClip(clip)));
  const moment = data.moments.find((item) => item.id === clip.moment_id);

  const playSegment = () => {
    const video = videoRef.current;
    if (!video) return;
    video.currentTime = draft.start;
    void video.play();
  };

  return (
    <div className="space-y-6">
      <div>
        <Link
          to={`/p/${projectId}`}
          className="mb-5 inline-flex items-center gap-1.5 text-[11px] text-dim transition-colors hover:text-muted"
        >
          <ArrowLeft size={12} /> {project.title}
        </Link>
        <PageHeader
          eyebrow="Éditeur de clip"
          title={draft.title || "Clip sans titre"}
          subtitle={
            <span className="mono-num flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-dim">
              <span>
                {clock(draft.start)} → {clock(draft.end)}
              </span>
              <span>·</span>
              <span>{duration(draft.end - draft.start)}</span>
              <span>·</span>
              <span>{draft.aspect}</span>
              <span>·</span>
              <StatusPill status={clip.status} />
            </span>
          }
          actions={
            <>
              {ready ? (
                <a
                  href={clip.output_url}
                  download
                  className={buttonVariants({ variant: "secondary", size: "sm" })}
                >
                  <Download size={13} /> Télécharger
                </a>
              ) : null}
              <Button variant="ghost" size="sm" onClick={() => setConfirmDelete(true)}>
                <Trash2 size={13} />
              </Button>
            </>
          }
        />
      </div>

      {render.isError || save.isError || remove.isError ? (
        <ErrorBox
          message={
            (render.error as Error | null)?.message ||
            (save.error as Error | null)?.message ||
            (remove.error as Error | null)?.message ||
            ""
          }
        />
      ) : null}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.45fr)_minmax(320px,0.9fr)]">
        <section className="space-y-4">
          <div className="panel overflow-hidden">
            <div className="relative flex justify-center bg-ink p-3">
              {ready ? (
                <video
                  key={clip.output_url}
                  src={clip.output_url}
                  poster={clip.poster_url || undefined}
                  controls
                  playsInline
                  className="max-h-[62vh] w-auto max-w-full rounded-lg ring-1 ring-white/10"
                />
              ) : (
                <>
                  <video
                    key={project.video_url}
                    ref={videoRef}
                    src={project.video_url}
                    poster={project.poster_url || undefined}
                    controls
                    playsInline
                    className="max-h-[62vh] w-auto max-w-full rounded-lg ring-1 ring-white/10"
                    onTimeUpdate={(event) => {
                      if (event.currentTarget.currentTime >= draft.end) {
                        event.currentTarget.pause();
                      }
                    }}
                  />
                  {rendering ? (
                    <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-ink/70 backdrop-blur-sm">
                      <Loader2 size={22} className="animate-spin text-amber" />
                      <p className="text-[12px] text-text">
                        {activeJob?.stage || "Rendu du clip"}
                      </p>
                      <div className="w-52">
                        <Progress value={activeJob?.progress ?? 0.1} />
                      </div>
                    </div>
                  ) : null}
                </>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-3 border-t border-line-soft px-4 py-3">
              <Button size="sm" variant="secondary" onClick={playSegment} disabled={ready}>
                <Play size={13} /> Lire l'extrait
              </Button>
              <span className="mono-num text-[10.5px] text-dim">
                {ready
                  ? "Aperçu du rendu MP4"
                  : `Source limitée à ${clock(draft.start)} – ${clock(draft.end)}`}
              </span>
              {dirty ? (
                <span className="ml-auto text-[10.5px] text-amber">Modifications non rendues</span>
              ) : saved ? (
                <span className="ml-auto text-[10.5px] text-mint">Réglages enregistrés</span>
              ) : null}
            </div>
          </div>

          <div className="panel p-5">
            <div className="flex items-center justify-between gap-3">
              <p className="eyebrow">Points de coupe</p>
              <span className="text-[10px] text-dim">
                max {settings.data.clip_max_s.toFixed(0)} s
              </span>
            </div>
            <p className="mt-1 text-[11px] text-dim">Ajuste le début et la fin, puis rends.</p>
            <div className="mt-4">
              <TrimBar
                total={project.duration}
                start={draft.start}
                end={draft.end}
                maxDuration={settings.data.clip_max_s}
                onChange={(start, end) => update({ start, end })}
              />
            </div>
            {tooShort || tooLong ? (
              <p className="mt-3 text-[11px] text-coral">
                {tooShort
                  ? "Le clip doit durer au moins une seconde."
                  : `Le clip dépasse la durée maximale de ${settings.data.clip_max_s.toFixed(0)} s.`}
              </p>
            ) : null}
          </div>

          <div className="panel p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="eyebrow">Sous-titres générés</p>
                <p className="mt-1 text-[11px] text-dim">
                  Mot par mot, brûlés au rendu. La correction manuelle viendra après le MVP.
                </p>
              </div>
              <span className="mono-num text-[11px] text-dim">{subtitles.length}</span>
            </div>
            <div className="mt-4 max-h-44 space-y-1.5 overflow-y-auto pr-2">
              {subtitles.length === 0 ? (
                <p className="text-[11px] text-dim">
                  Les sous-titres apparaîtront après le premier rendu.
                </p>
              ) : (
                subtitles.map((line, index) => (
                  <div
                    key={index}
                    className="grid grid-cols-[46px_1fr] gap-2 text-[11.5px] leading-relaxed"
                  >
                    <span className="mono-num text-[9.5px] text-dim">
                      {line.start_time.toFixed(1)}s
                    </span>
                    <span className="text-muted">{line.text}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </section>

        <aside className="space-y-4">
          <div className="panel p-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="eyebrow">Réglages du montage</p>
                <p className="mt-1 text-[11px] text-dim">
                  Appliqués au prochain rendu.
                </p>
              </div>
              {moment ? <ScoreRing score={moment.score} size={46} stroke={3} /> : null}
            </div>

            <div className="mt-5 space-y-4">
              <Field label="Titre / accroche">
                <Input
                  value={draft.title}
                  onChange={(event) =>
                    update({ title: event.target.value, hook: event.target.value })
                  }
                />
              </Field>

              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">Format</span>
                <Segmented
                  value={draft.aspect}
                  onChange={(value) => update({ aspect: value })}
                  options={[
                    { value: "9:16", label: "9:16" },
                    { value: "1:1", label: "1:1" },
                    { value: "16:9", label: "16:9" },
                    { value: "4:5", label: "4:5" },
                  ]}
                />
              </div>

              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">Cadrage</span>
                <Select
                  value={draft.reframe}
                  onValueChange={(value) => update({ reframe: value })}
                  options={Object.entries(REFRAMES).map(([value, label]) => ({ value, label }))}
                  ariaLabel="Mode de cadrage"
                />
              </div>

              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">Style de sous-titres</span>
                <Select
                  value={draft.preset}
                  onValueChange={(value) => update({ preset: value })}
                  options={(settings.data.subtitle_presets.length
                    ? settings.data.subtitle_presets
                    : ["impact", "clean", "punch"]
                  ).map((value) => ({ value, label: PRESETS[value] ?? value }))}
                  ariaLabel="Style de sous-titres"
                />
              </div>

              <Field label="Watermark" hint="optionnel">
                <Input
                  value={draft.watermark}
                  placeholder="@toncompte"
                  onChange={(event) => update({ watermark: event.target.value })}
                />
              </Field>

              <Switch
                checked={draft.progressBar}
                onCheckedChange={(checked) => update({ progressBar: checked })}
                label="Barre de progression"
              />
            </div>
          </div>

          <div className="panel p-5">
            <div className="flex items-center justify-between gap-3">
              <div>
                <p className="eyebrow">Rendu</p>
                <p className="mt-1 text-[11px] text-dim">
                  H.264 + AAC · 1080p · faststart
                </p>
              </div>
              <StatusPill status={clip.status} />
            </div>

            {rendering ? (
              <div className="mt-4 space-y-2">
                <Progress value={activeJob?.progress ?? 0.08} />
                <p className="text-[11px] text-dim">
                  {activeJob?.message || activeJob?.stage || "Préparation du rendu…"}
                </p>
              </div>
            ) : null}

            {clip.error ? (
              <div className="mt-4">
                <ErrorBox message={clip.error} />
              </div>
            ) : null}

            <div className="mt-5 flex flex-col gap-2">
              <Button
                variant="primary"
                onClick={() => render.mutate(draft)}
                disabled={render.isPending || rendering || tooShort || tooLong}
              >
                {render.isPending || rendering ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <Wand2 size={14} />
                )}
                {rendering ? "Rendu en cours…" : ready ? "Rendre à nouveau" : "Rendre le clip"}
              </Button>
              <Button
                variant="secondary"
                onClick={() => save.mutate(draft)}
                disabled={save.isPending || !dirty}
              >
                {save.isPending ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
                Enregistrer les réglages
              </Button>
              {ready ? (
                <a
                  href={clip.output_url}
                  download
                  className={cn(buttonVariants({ variant: "ghost" }), "justify-center")}
                >
                  <Download size={14} /> Télécharger le MP4
                </a>
              ) : null}
            </div>
          </div>

          {moment ? (
            <div className="rounded-[18px] border border-line-soft bg-panel/50 p-5">
              <div className="flex items-center justify-between gap-2">
                <CategoryBadge category={moment.category} />
                <span className="mono-num text-[10px] text-dim">
                  {moment.start_clock} – {moment.end_clock}
                </span>
              </div>
              <p className="mt-3 text-[12px] leading-relaxed text-muted">« {moment.quote} »</p>
              {moment.justification ? (
                <p className="mt-2 text-[11px] leading-relaxed text-dim">
                  {moment.justification}
                </p>
              ) : null}
            </div>
          ) : null}
        </aside>
      </div>

      <Dialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title="Supprimer ce clip ?"
        description="Le MP4, le poster et les sous-titres seront retirés. Le passage d'origine reste dans le projet."
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
            Annuler
          </Button>
          <Button variant="danger" onClick={() => remove.mutate()} disabled={remove.isPending}>
            {remove.isPending ? <Loader2 size={14} className="animate-spin" /> : <Trash2 size={14} />}
            Supprimer
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
