import { Clock3, Feather, ScanFace, Subtitles, Wand2 } from "lucide-react";

import type { Job, Project } from "../lib/api";
import { cn } from "../lib/cn";
import { Progress } from "./ui/progress";

const STEPS = [
  { label: "Import", detail: "Audio extrait, métadonnées vérifiées", to: 0.06 },
  { label: "Transcription", detail: "Whisper, mot par mot", to: 0.7 },
  { label: "Compréhension", detail: "Passages repérés par blocs", to: 0.97 },
  { label: "Sélection", detail: "Coupes ancrées sur les phrases", to: 1 },
];

export function JobPanel({ project, job }: { project: Project; job: Job | null }) {
  const progress = Math.max(0, Math.min(1, job?.progress ?? project.progress));
  const message = job?.message || job?.stage || project.stage || "Préparation";
  const active = STEPS.findIndex((step) => progress < step.to);
  const current = active === -1 ? STEPS.length - 1 : active;

  return (
    <section className="panel relative overflow-hidden p-6 sm:p-8">
      <div className="pointer-events-none absolute -right-20 -top-24 h-64 w-64 rounded-full bg-amber/10 blur-3xl" />
      <div className="relative">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="eyebrow">Traitement en cours</p>
            <h2 className="mt-2 max-w-xl font-display text-3xl leading-tight sm:text-4xl">
              {message}
            </h2>
          </div>
          <div className="text-right">
            <span className="mono-num text-4xl font-medium text-amber">
              {Math.round(progress * 100)}
            </span>
            <span className="mono-num text-sm text-dim"> %</span>
          </div>
        </div>

        <Progress value={progress} className="mt-6 h-2" />

        <ol className="mt-7 grid gap-4 sm:grid-cols-4">
          {STEPS.map((step, index) => {
            const done = progress >= step.to - 0.001;
            const isCurrent = index === current && !done;
            return (
              <li key={step.label} className="flex gap-3">
                <span
                  className={cn(
                    "mono-num mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full border text-[11px]",
                    done
                      ? "border-mint/40 bg-mint/10 text-mint"
                      : isCurrent
                        ? "border-amber/50 bg-amber/10 text-amber"
                        : "border-line text-dim",
                  )}
                >
                  {String(index + 1).padStart(2, "0")}
                </span>
                <div>
                  <p
                    className={cn(
                      "text-[13px] font-medium",
                      done ? "text-text" : isCurrent ? "text-amber" : "text-dim",
                    )}
                  >
                    {step.label}
                  </p>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-dim">{step.detail}</p>
                </div>
              </li>
            );
          })}
        </ol>

        <div className="mt-7 flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-line-soft pt-5 text-[11px] text-dim">
          <span className="inline-flex items-center gap-1.5">
            <Clock3 size={13} className="text-muted" />
            Whisper tourne en local : compte 20 à 40 min pour 4 h de vidéo.
          </span>
          <span className="inline-flex items-center gap-1.5">
            <Feather size={13} className="text-muted" />
            Tu peux fermer cet onglet, le traitement continue.
          </span>
        </div>
        <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-[11px] text-dim">
          <span className="inline-flex items-center gap-1.5">
            <Subtitles size={13} /> Transcription horodatée
          </span>
          <span className="inline-flex items-center gap-1.5">
            <Wand2 size={13} /> Score pondéré sur 6 critères
          </span>
          <span className="inline-flex items-center gap-1.5">
            <ScanFace size={13} /> Recadrage 9:16 au montage
          </span>
        </div>
      </div>
    </section>
  );
}
