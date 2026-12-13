import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CalendarClock,
  ExternalLink,
  Loader2,
  Music2,
  RotateCcw,
  Settings2,
  Youtube,
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorBox, PageHeader } from "../components/PageHeader";
import { StatusPill } from "../components/StatusPill";
import { Button, buttonVariants } from "../components/ui/button";
import { Skeleton } from "../components/ui/progress";
import { api, type Publication } from "../lib/api";
import { cn } from "../lib/cn";
import {
  canCancelPublication,
  isPublicationActive,
  isPublicationUpcoming,
  PLATFORM_LABEL,
} from "../lib/publications";

function formatWhen(value: string): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function PublicationRow({
  item,
  onCancel,
  onRetry,
  busy,
}: {
  item: Publication;
  onCancel: (id: string) => void;
  onRetry: (id: string) => void;
  busy: boolean;
}) {
  return (
    <div className="panel flex flex-wrap items-start justify-between gap-4 p-4">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <StatusPill status={item.status} />
          <span className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-0.5 text-[9.5px] uppercase tracking-wider text-dim">
            {item.platform === "tiktok" ? <Music2 size={10} /> : <Youtube size={10} />}
            {PLATFORM_LABEL[item.platform] ?? item.platform}
          </span>
          <span className="mono-num text-[10.5px] text-dim">
            {item.publish_at
              ? formatWhen(item.publish_at)
              : item.uploaded_at
                ? formatWhen(item.uploaded_at)
                : formatWhen(item.created_at)}
          </span>
          {item.channel ? (
            <span className="text-[10.5px] text-dim">· {item.channel}</span>
          ) : null}
        </div>
        <p className="mt-2 truncate text-[13px] text-text">{item.title}</p>
        <p className="mt-0.5 truncate text-[11px] text-dim">
          {item.project_title} · {item.clip_title}
        </p>
        {item.error ? (
          <p className="mt-1.5 text-[10.5px] leading-relaxed text-coral">{item.error}</p>
        ) : null}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {item.video_url ? (
          <a
            href={item.video_url}
            target="_blank"
            rel="noreferrer"
            className={buttonVariants({ variant: "ghost", size: "sm" })}
          >
            <ExternalLink size={13} /> Voir
          </a>
        ) : null}
        {item.status === "failed" ? (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => onRetry(item.id)}
            disabled={busy}
          >
            {busy ? <Loader2 size={13} className="animate-spin" /> : <RotateCcw size={13} />}
            Relancer
          </Button>
        ) : null}
        {canCancelPublication(item) ? (
          <Button variant="ghost" size="sm" onClick={() => onCancel(item.id)} disabled={busy}>
            Annuler
          </Button>
        ) : null}
      </div>
    </div>
  );
}

function Section({
  title,
  description,
  items,
  empty,
  onCancel,
  onRetry,
  busy,
}: {
  title: string;
  description: string;
  items: Publication[];
  empty: string;
  onCancel: (id: string) => void;
  onRetry: (id: string) => void;
  busy: boolean;
}) {
  return (
    <section className="space-y-3">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-[14px] font-medium text-text">{title}</h2>
        <p className="text-[11px] text-dim">{description}</p>
      </div>
      {items.length === 0 ? (
        <div className="rounded-[18px] border border-dashed border-line bg-panel/40 px-5 py-8 text-center text-[12px] text-dim">
          {empty}
        </div>
      ) : (
        <div className="space-y-2">
          {items.map((item) => (
            <PublicationRow
              key={item.id}
              item={item}
              onCancel={onCancel}
              onRetry={onRetry}
              busy={busy}
            />
          ))}
        </div>
      )}
    </section>
  );
}

export default function PublicationsPage() {
  const queryClient = useQueryClient();
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const query = useQuery({
    queryKey: ["publications"],
    queryFn: () => api.publications({ limit: 200 }),
    refetchInterval: (current) => {
      const items = current.state.data?.publications ?? [];
      return items.some(isPublicationActive) ? 4000 : false;
    },
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["publications"] });
    void queryClient.invalidateQueries({ queryKey: ["settings"] });
  };

  const cancel = useMutation({
    mutationFn: (id: string) => api.cancelPublication(id),
    onSuccess: () => {
      setFeedback({ ok: true, text: "Publication annulée." });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const retry = useMutation({
    mutationFn: (id: string) => api.retryPublication(id),
    onSuccess: () => {
      setFeedback({ ok: true, text: "Publication relancée." });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  if (query.isPending) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (query.isError) {
    return <ErrorBox message={(query.error as Error).message} />;
  }

  const { publications, youtube, tiktok } = query.data;
  const upcoming = publications
    .filter(isPublicationUpcoming)
    .sort((left, right) =>
      (left.publish_at || left.created_at).localeCompare(right.publish_at || right.created_at),
    );
  const history = publications.filter((item) => !isPublicationUpcoming(item));
  const busy = cancel.isPending || retry.isPending;
  const missing = [
    !youtube.connected ? "YouTube" : "",
    !tiktok.connected ? "TikTok" : "",
  ].filter(Boolean);

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Publications"
        title="Ce qui part sur les réseaux, et quand."
        subtitle="YouTube publie à l'heure prévue une fois l'envoi fait. TikTok est déclenché par Pehi-Clip à l'échéance : le serveur doit tourner à ce moment-là."
        actions={
          <Link
            to="/settings"
            className={buttonVariants({ variant: "secondary", size: "sm" })}
          >
            <Settings2 size={13} />
            Réglages de publication
          </Link>
        }
      />

      {missing.length > 0 ? (
        <div className="rounded-xl border border-amber/30 bg-amber/10 px-4 py-3 text-[12px] leading-relaxed text-amber">
          {missing.join(" et ")} non connecté{missing.length > 1 ? "s" : ""}.{" "}
          <Link to="/settings" className="underline underline-offset-4">
            Ouvrir les réglages
          </Link>
        </div>
      ) : null}

      {feedback ? (
        <p
          className={cn(
            "text-[11.5px] leading-relaxed",
            feedback.ok ? "text-mint" : "text-coral",
          )}
        >
          {feedback.text}
        </p>
      ) : null}

      {publications.length === 0 ? (
        <EmptyState
          icon={<CalendarClock size={18} />}
          title="Aucune publication"
          description="Rendez un clip, puis programmez son envoi depuis l'éditeur. Le calendrier et les statuts apparaîtront ici."
          action={
            <Link to="/" className={buttonVariants({ variant: "primary" })}>
              Retour au tableau de bord
            </Link>
          }
        />
      ) : (
        <>
          <Section
            title="À venir"
            description={`${upcoming.length} en attente`}
            items={upcoming}
            empty="Aucune publication planifiée. Ouvrez un clip rendu et utilisez « Publier »."
            onCancel={(id) => cancel.mutate(id)}
            onRetry={(id) => retry.mutate(id)}
            busy={busy}
          />

          <Section
            title="Historique"
            description={`${history.length} publication(s)`}
            items={history}
            empty="Rien encore : les envois terminés apparaîtront ici."
            onCancel={(id) => cancel.mutate(id)}
            onRetry={(id) => retry.mutate(id)}
            busy={busy}
          />
        </>
      )}
    </div>
  );
}
