import { LOCALES, LOCALE_LABELS, type Locale } from "../i18n/core";
import { useI18n } from "../i18n";
import { cn } from "../lib/cn";

export function LanguageSwitcher({
  compact = false,
  className,
}: {
  compact?: boolean;
  className?: string;
}) {
  const { locale, setLocale, t } = useI18n();

  return (
    <div
      role="group"
      aria-label={t("language.label")}
      className={cn(
        "inline-flex items-center gap-0.5 rounded-full border border-line bg-ink/60 p-0.5",
        className,
      )}
    >
      {LOCALES.map((value: Locale) => {
        const active = value === locale;
        return (
          <button
            key={value}
            type="button"
            onClick={() => setLocale(value)}
            aria-pressed={active}
            title={LOCALE_LABELS[value]}
            className={cn(
              "rounded-full font-medium uppercase tracking-[0.08em] transition-colors",
              compact ? "px-1.5 py-0.5 text-[9px]" : "px-2 py-1 text-[10px]",
              active
                ? "bg-raised text-text shadow-[inset_0_0_0_1px_rgba(255,255,255,0.06)]"
                : "text-dim hover:text-muted",
            )}
          >
            {t(`language.short.${value}`)}
            <span className="sr-only"> — {LOCALE_LABELS[value]}</span>
          </button>
        );
      })}
    </div>
  );
}
