import type { InputHTMLAttributes, ReactNode, TextareaHTMLAttributes } from "react";

import { cn } from "../../lib/cn";

const base =
  "w-full rounded-xl border border-line bg-ink/60 px-3.5 text-sm text-text placeholder:text-dim transition-colors focus:border-amber/60 focus:outline-none focus:ring-1 focus:ring-amber/25 disabled:opacity-50";

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={cn(base, "h-11", className)} {...props} />;
}

export function Textarea({ className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={cn(base, "min-h-24 py-3 leading-relaxed", className)} {...props} />;
}

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <label className={cn("block space-y-2", className)}>
      <span className="flex items-baseline justify-between gap-3">
        <span className="text-[13px] font-medium text-text/90">{label}</span>
        {hint ? <span className="text-[11px] text-dim">{hint}</span> : null}
      </span>
      {children}
    </label>
  );
}
