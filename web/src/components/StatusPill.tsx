import { cn } from "../lib/cn";

const MAP: Record<string, { label: string; className: string; pulse?: boolean }> = {
  queued: { label: "En file", className: "text-muted border-line bg-raised", pulse: true },
  processing: { label: "Traitement", className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  running: { label: "En cours", className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  rendering: { label: "Rendu", className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  ready: { label: "Prêt", className: "text-mint border-mint/30 bg-mint/10" },
  done: { label: "Terminé", className: "text-mint border-mint/30 bg-mint/10" },
  draft: { label: "Brouillon", className: "text-muted border-line bg-raised" },
  failed: { label: "Échec", className: "text-coral border-coral/30 bg-coral/10" },
  cancelled: { label: "Annulé", className: "text-dim border-line bg-raised" },
  uploading: { label: "Envoi", className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  uploaded: { label: "Brouillon prêt", className: "text-mint border-mint/30 bg-mint/10" },
  scheduled: { label: "Programmée", className: "text-amber border-amber/30 bg-amber/10" },
  published: { label: "Publiée", className: "text-mint border-mint/30 bg-mint/10" },
};

export function StatusPill({ status, className }: { status: string; className?: string }) {
  const meta = MAP[status] ?? MAP.draft;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium",
        meta.className,
        className,
      )}
    >
      <span
        className={cn(
          "h-1.5 w-1.5 rounded-full bg-current",
          meta.pulse ? "animate-pulse-soft" : "",
        )}
      />
      {meta.label}
    </span>
  );
}
