import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import {
  DEFAULT_LOCALE,
  LOCALE_STORAGE_KEY,
  detectLocale,
  intlLocale,
  setActiveLocale,
  translate,
  type Locale,
  type Translate,
} from "./core";

interface I18nContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  t: Translate;
  intl: string;
}

const I18nContext = createContext<I18nContextValue>({
  locale: DEFAULT_LOCALE,
  setLocale: () => {},
  t: translate,
  intl: intlLocale(DEFAULT_LOCALE),
});

function persistLocale(locale: Locale): void {
  try {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, locale);
  } catch {
    /* storage can be unavailable (private mode) */
  }
  // Background jobs and the CLI read this stored preference, so the whole
  // app keeps speaking the same language.
  void fetch("/api/settings/language", {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      "Accept-Language": locale,
    },
    body: JSON.stringify({ language: locale }),
  }).catch(() => {
    /* the API may not be up yet; the next switch will retry */
  });
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(detectLocale);

  useEffect(() => {
    setActiveLocale(locale);
    persistLocale(locale);
    document.title = translate("app.title");
    document
      .querySelector('meta[name="description"]')
      ?.setAttribute("content", translate("app.description"));
  }, [locale]);

  const setLocale = useCallback((next: Locale) => {
    // Point `translate()` at the new locale before the state update triggers a
    // render, otherwise the first frame after a switch keeps the old language.
    setActiveLocale(next);
    setLocaleState(next);
  }, []);

  const value = useMemo<I18nContextValue>(
    () => ({ locale, setLocale, t: translate, intl: intlLocale(locale) }),
    [locale, setLocale],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}
