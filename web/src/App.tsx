import { useQuery } from "@tanstack/react-query";
import { CalendarClock, Clapperboard, LayoutGrid, Mic2, Plus, Settings2 } from "lucide-react";
import { Link, NavLink, Outlet, Route, Routes, useLocation } from "react-router-dom";

import { LanguageSwitcher } from "./components/LanguageSwitcher";
import { buttonVariants } from "./components/ui/button";
import { useI18n } from "./i18n";
import { api } from "./lib/api";
import { cn } from "./lib/cn";
import Dashboard from "./pages/Dashboard";
import Editor from "./pages/Editor";
import LyricsPage from "./pages/Lyrics";
import LyricsNew from "./pages/LyricsNew";
import LyricsVideo from "./pages/LyricsVideo";
import MotionPage from "./pages/Motion";
import MotionFilm from "./pages/MotionFilm";
import MotionNew from "./pages/MotionNew";
import NewProject from "./pages/NewProject";
import ProjectPage from "./pages/Project";
import PublicationsPage from "./pages/Publications";
import SettingsPage from "./pages/Settings";

function Brand() {
  return (
    <Link to="/" className="flex items-center gap-2.5">
      <span className="grid h-8 w-8 place-items-center rounded-[10px] bg-amber font-display text-[22px] leading-none text-ink">
        p
      </span>
      <span className="flex items-baseline gap-1.5">
        <span className="font-display text-[26px] leading-none">pehi</span>
        <span className="font-mono text-[10px] uppercase tracking-[0.24em] text-dim">clip</span>
      </span>
    </Link>
  );
}

function Shell() {
  const { t } = useI18n();
  const location = useLocation();
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  const configured = settings.data?.ai.configured;
  const provider = settings.data?.ai.provider ?? "—";
  const model = settings.data?.ai.model || t("shell.defaultModel");
  const onDashboard = location.pathname === "/";

  const nav = [
    { to: "/", label: t("nav.dashboard"), icon: LayoutGrid, end: true },
    { to: "/new", label: t("nav.new"), icon: Plus, end: false },
    { to: "/motion", label: t("nav.motion"), icon: Clapperboard, end: false },
    { to: "/lyrics", label: t("nav.lyrics"), icon: Mic2, end: false },
    { to: "/publications", label: t("nav.publications"), icon: CalendarClock, end: false },
    { to: "/settings", label: t("nav.settings"), icon: Settings2, end: false },
  ];

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[232px_minmax(0,1fr)]">
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-line-soft px-5 py-6 lg:flex">
        <Brand />
        <nav className="mt-10 space-y-0.5">
          {nav.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cn(
                  "group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] transition-colors",
                  isActive
                    ? "bg-raised text-text shadow-[inset_0_0_0_1px_rgba(255,255,255,0.04)]"
                    : "text-muted hover:bg-panel hover:text-text",
                )
              }
            >
              <item.icon size={15} className="text-dim group-hover:text-muted" />
              {item.label}
            </NavLink>
          ))}
        </nav>

        <div className="mt-auto space-y-3">
          <LanguageSwitcher className="w-full justify-center" />
          <Link
            to="/settings"
            className="block rounded-xl border border-line-soft bg-panel p-3 transition-colors hover:border-line"
          >
            <div className="flex items-center gap-2">
              <span
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  configured ? "bg-mint" : "bg-coral",
                )}
              />
              <span className="text-[11px] font-medium text-text/90">
                {configured ? t("shell.aiConfigured") : t("shell.aiMissing")}
              </span>
            </div>
            <p className="mono-num mt-1.5 truncate text-[10px] text-dim">
              {provider} / {model}
            </p>
          </Link>
          <p className="px-1 text-[10px] text-dim">
            {t("shell.openSource")}
            <br />
            <span className="text-dim/70">{t("shell.localProcessing")}</span>
          </p>
        </div>
      </aside>

      <div className="min-w-0">
        <header className="sticky top-0 z-40 flex items-center justify-between gap-2 border-b border-line-soft bg-canvas/85 px-3 py-3 backdrop-blur sm:px-5 lg:hidden">
          <Brand />
          <div className="flex min-w-0 items-center gap-2">
            <LanguageSwitcher className="hidden min-[480px]:inline-flex" />
            <nav className="flex items-center gap-0 sm:gap-1">
              {nav.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  aria-label={item.label}
                  className={({ isActive }) =>
                    cn(
                      "grid h-7 w-7 place-items-center rounded-full transition-colors sm:h-9 sm:w-9",
                      isActive ? "bg-raised text-text" : "text-dim hover:text-text",
                    )
                  }
                >
                  <item.icon size={15} />
                </NavLink>
              ))}
            </nav>
          </div>
        </header>

        <main
          className={cn(
            "mx-auto w-full max-w-[1180px] px-5 pb-24 sm:px-8",
            onDashboard ? "pt-8 lg:pt-10" : "pt-8 lg:pt-10",
          )}
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function NotFound() {
  const { t } = useI18n();
  return (
    <div className="flex min-h-[60vh] flex-col items-center justify-center text-center">
      <p className="eyebrow">{t("notFound.eyebrow")}</p>
      <h1 className="mt-3 font-display text-4xl">{t("notFound.title")}</h1>
      <p className="mt-3 max-w-sm text-sm text-muted">{t("notFound.body")}</p>
      <Link to="/" className={cn(buttonVariants({ variant: "primary" }), "mt-6")}>
        {t("notFound.action")}
      </Link>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Dashboard />} />
        <Route path="new" element={<NewProject />} />
        <Route path="motion" element={<MotionPage />} />
        <Route path="motion/new" element={<MotionNew />} />
        <Route path="motion/:motionId" element={<MotionFilm />} />
        <Route path="lyrics" element={<LyricsPage />} />
        <Route path="lyrics/new" element={<LyricsNew />} />
        <Route path="lyrics/:lyricId" element={<LyricsVideo />} />
        <Route path="p/:projectId" element={<ProjectPage />} />
        <Route path="p/:projectId/clip/:clipId" element={<Editor />} />
        <Route path="publications" element={<PublicationsPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
