import { en, type MessageKey } from "./messages/en";
import { fr } from "./messages/fr";

export type Locale = "en" | "fr";

export const DEFAULT_LOCALE: Locale = "en";
export const LOCALE_STORAGE_KEY = "pehi.lang";

export const LOCALE_LABELS: Record<Locale, string> = {
  en: "English",
  fr: "Français",
};

export const LOCALES: Locale[] = ["en", "fr"];

export type Translate = (
  key: MessageKey | (string & {}),
  params?: Record<string, string | number>,
) => string;

export function normalizeLocale(value: string | null | undefined): Locale | null {
  if (!value) return null;
  const tag = value.trim().toLowerCase().split(/[-_;,]/)[0];
  if (tag === "en" || tag === "fr") return tag;
  return null;
}

export function detectLocale(): Locale {
  if (typeof window === "undefined") return DEFAULT_LOCALE;
  try {
    const stored = normalizeLocale(window.localStorage.getItem(LOCALE_STORAGE_KEY));
    if (stored) return stored;
  } catch {
    /* storage can be unavailable (private mode) */
  }
  const candidates = window.navigator.languages?.length
    ? window.navigator.languages
    : [window.navigator.language];
  for (const candidate of candidates) {
    const locale = normalizeLocale(candidate);
    if (locale) return locale;
  }
  return DEFAULT_LOCALE;
}

let activeLocale: Locale = detectLocale();

export function getLocale(): Locale {
  return activeLocale;
}

export function setActiveLocale(locale: Locale): void {
  activeLocale = locale;
  if (typeof document !== "undefined") {
    document.documentElement.lang = locale;
  }
}

function interpolate(template: string, params?: Record<string, string | number>): string {
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) => {
    const value = params[name];
    return value === undefined || value === null ? match : String(value);
  });
}

export const translate: Translate = (key, params) => {
  const dictionary = activeLocale === "fr" ? fr : en;
  const template =
    (dictionary as Record<string, string>)[key] ??
    (en as Record<string, string>)[key] ??
    key;
  return interpolate(template, params);
};

/** Locale-aware Intl locale tag (fr-FR, en-US). */
export function intlLocale(locale: Locale = activeLocale): string {
  return locale === "fr" ? "fr-FR" : "en-US";
}
