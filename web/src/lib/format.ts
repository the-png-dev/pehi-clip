import { getLocale, intlLocale, translate } from "../i18n/core";

export function clock(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  return [hours, minutes, secs].map((value) => String(value).padStart(2, "0")).join(":");
}

export function clockMs(seconds: number): string {
  const total = Math.max(0, seconds);
  const whole = Math.floor(total);
  const millis = Math.round((total - whole) * 1000);
  return `${clock(whole)}.${String(millis).padStart(3, "0")}`;
}

export function duration(seconds: number): string {
  const value = Math.max(0, seconds);
  if (value < 60) return `${Math.round(value)} s`;
  const minutes = Math.floor(value / 60);
  const secs = Math.round(value % 60);
  if (minutes < 60) return `${minutes} min ${String(secs).padStart(2, "0")}`;
  const hours = Math.floor(minutes / 60);
  return `${hours} h ${String(minutes % 60).padStart(2, "0")}`;
}

export function compactDuration(seconds: number): string {
  const value = Math.max(0, seconds);
  if (value < 60) return `${Math.round(value)} s`;
  if (value < 3600) return `${Math.round(value / 60)} min`;
  const hours = new Intl.NumberFormat(intlLocale(getLocale()), {
    minimumFractionDigits: value < 36000 ? 1 : 0,
    maximumFractionDigits: value < 36000 ? 1 : 0,
  }).format(value / 3600);
  return `${hours} h`;
}

export function fileSize(bytes: number): string {
  const number = (value: number, digits: number) =>
    new Intl.NumberFormat(intlLocale(getLocale()), {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(value);
  if (bytes < 1024 * 1024) {
    return `${Math.round(bytes / 1024)} ${translate("format.kilobytes")}`;
  }
  if (bytes < 1024 * 1024 * 1024) {
    return `${number(bytes / 1024 / 1024, 1)} ${translate("format.megabytes")}`;
  }
  return `${number(bytes / 1024 / 1024 / 1024, 2)} ${translate("format.gigabytes")}`;
}

export function relativeDate(iso: string): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  const diff = Date.now() - date.getTime();
  const minutes = Math.round(diff / 60000);
  if (minutes < 1) return translate("format.justNow");
  if (minutes < 60) return translate("format.minutesAgo", { n: minutes });
  const hours = Math.round(minutes / 60);
  if (hours < 24) return translate("format.hoursAgo", { n: hours });
  const days = Math.round(hours / 24);
  if (days < 7) return translate("format.daysAgo", { n: days });
  return new Intl.DateTimeFormat(intlLocale(getLocale()), {
    day: "numeric",
    month: "short",
  }).format(date);
}

export function dateTime(iso: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(intlLocale(getLocale()), {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function categoryLabel(category: string): string {
  const label = translate(`category.${category}`);
  return label === `category.${category}` ? category : label;
}

export function aspectLabel(aspect: string): string {
  const label = translate(`aspect.${aspect}`);
  return label === `aspect.${aspect}` ? aspect : label;
}

export const CATEGORY_COLORS: Record<string, string> = {
  controverse: "text-coral border-coral/30 bg-coral/10",
  emotion: "text-amber border-amber/30 bg-amber/10",
  pedagogie: "text-mint border-mint/30 bg-mint/10",
  anecdote: "text-sky-300 border-sky-300/30 bg-sky-300/10",
  humour: "text-violet-300 border-violet-300/30 bg-violet-300/10",
  reaction: "text-text border-line bg-raised",
  autre: "text-muted border-line bg-raised",
};

export function scoreTone(score: number): string {
  if (score >= 80) return "text-amber";
  if (score >= 60) return "text-text";
  return "text-muted";
}
