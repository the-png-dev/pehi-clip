import { CATEGORY_COLORS, CATEGORY_LABELS } from "../lib/format";
import { cn } from "../lib/cn";

export function CategoryBadge({ category, className }: { category: string; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.12em]",
        CATEGORY_COLORS[category] ?? CATEGORY_COLORS.autre,
        className,
      )}
    >
      {CATEGORY_LABELS[category] ?? category}
    </span>
  );
}
