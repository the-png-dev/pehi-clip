import { useI18n } from "../i18n";
import { cn } from "../lib/cn";

const MAP: Record<string, { className: string; pulse?: boolean }> = {
  queued: { className: "text-muted border-line bg-raised", pulse: true },
  processing: { className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  running: { className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  rendering: { className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  planning: { className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  planned: { className: "text-amber border-amber/30 bg-amber/10" },
  ready: { className: "text-mint border-mint/30 bg-mint/10" },
  done: { className: "text-mint border-mint/30 bg-mint/10" },
  draft: { className: "text-muted border-line bg-raised" },
  failed: { className: "text-coral border-coral/30 bg-coral/10" },
  cancelled: { className: "text-dim border-line bg-raised" },
  uploading: { className: "text-amber border-amber/30 bg-amber/10", pulse: true },
  uploaded: { className: "text-mint border-mint/30 bg-mint/10" },
  scheduled: { className: "text-amber border-amber/30 bg-amber/10" },
  published: { className: "text-mint border-mint/30 bg-mint/10" },
};

export function StatusPill({ status, className }: { status: string; className?: string }) {
  const { t } = useI18n();
  const meta = MAP[status] ?? MAP.draft;
  const key = `status.${status}`;
  const label = t(key);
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
      {label === key ? status : label}
    </span>
  );
}
