import { cn } from "../../lib/cn";

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  className,
  columns,
}: {
  value: T;
  options: { value: T; label: string; hint?: string }[];
  onChange: (value: T) => void;
  className?: string;
  columns?: number;
}) {
  const columnCount = columns ?? options.length;
  return (
    <div
      className={cn("grid gap-1 rounded-xl border border-line bg-ink/60 p-1", className)}
      style={{ gridTemplateColumns: `repeat(${columnCount}, minmax(0, 1fr))` }}
    >
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            onClick={() => onChange(option.value)}
            className={cn(
              "rounded-lg px-2 py-2 text-center transition-all duration-200",
              active
                ? "bg-raised text-text shadow-[inset_0_0_0_1px_rgba(247,181,65,0.28)]"
                : "text-dim hover:text-muted",
            )}
            aria-pressed={active}
          >
            <span className="block text-[12px] font-medium">{option.label}</span>
            {option.hint ? (
              <span className="mt-0.5 block text-[10px] uppercase tracking-wider opacity-60">
                {option.hint}
              </span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
