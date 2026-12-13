import type { ReactNode } from "react";

import { cn } from "../../lib/cn";

export function Card({
  icon,
  title,
  hint,
  children,
  className,
}: {
  icon: ReactNode;
  title: string;
  hint?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("panel p-5", className)}>
      <div className="flex items-start gap-3">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-line bg-raised text-amber">
          {icon}
        </span>
        <div>
          <h2 className="text-[14px] font-medium text-text">{title}</h2>
          {hint ? <p className="mt-0.5 text-[11px] leading-relaxed text-dim">{hint}</p> : null}
        </div>
      </div>
      <div className="mt-4">{children}</div>
    </section>
  );
}
