import { useI18n } from "../i18n";
import { cn } from "../lib/cn";
import { CATEGORY_COLORS } from "../lib/format";

export function CategoryBadge({ category, className }: { category: string; className?: string }) {
  const { t } = useI18n();
  const key = `category.${category}`;
  const label = t(key);
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[0.12em]",
        CATEGORY_COLORS[category] ?? CATEGORY_COLORS.autre,
        className,
      )}
    >
      {label === key ? category : label}
    </span>
  );
}
