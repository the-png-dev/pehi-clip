import { useMutation, useQuery } from "@tanstack/react-query";
import { FileVideo, Link2, Loader2, UploadCloud, X } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ErrorBox, PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Segmented } from "../components/ui/segmented";
import { Select } from "../components/ui/select";
import { useI18n } from "../i18n";
import { api } from "../lib/api";
import { cn } from "../lib/cn";
import { fileSize } from "../lib/format";

const LANGUAGE_VALUES = ["fr", "en", "es", "de", "it", "pt", "nl"] as const;

const VIDEO_EXTENSIONS = [".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ts", ".mts"];

const STEP_IDS = ["step1", "step2", "step3", "step4", "step5"] as const;

function isVideo(file: File): boolean {
  if (file.type.startsWith("video/")) return true;
  const lower = file.name.toLowerCase();
  return VIDEO_EXTENSIONS.some((extension) => lower.endsWith(extension));
}

export default function NewProject() {
  const { t, locale } = useI18n();
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<"file" | "url">("file");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState(locale === "fr" ? "fr" : "en");
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState("");

  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  const urlAllowed = settings.data?.ai.allow_url_import ?? true;
  const aiReady = settings.data?.ai.configured ?? true;

  const mutation = useMutation({
    mutationFn: (form: FormData) => api.createProject(form),
    onSuccess: ({ project }) => navigate(`/p/${project.id}`),
  });

  const languages = LANGUAGE_VALUES.map((value) => ({
    value,
    label: t(`languageName.${value}`),
  }));

  const accept = (candidate: File | null) => {
    setLocalError("");
    if (!candidate) return;
    if (!isVideo(candidate)) {
      setLocalError(t("new.error.notVideo"));
      return;
    }
    setFile(candidate);
    if (!title) setTitle(candidate.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
  };

  const submit = () => {
    setLocalError("");
    if (mode === "file" && !file) {
      setLocalError(t("new.error.noFile"));
      return;
    }
    if (mode === "url" && !/^https?:\/\/.+\..+/.test(url.trim())) {
      setLocalError(t("new.error.url"));
      return;
    }
    const form = new FormData();
    form.set("title", title.trim());
    form.set("language", language);
    if (mode === "file" && file) form.set("file", file);
    else form.set("source_url", url.trim());
    mutation.mutate(form);
  };

  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow={t("new.eyebrow")}
        title={t("new.title")}
        subtitle={t("new.subtitle")}
      />

      {!aiReady ? (
        <div className="rounded-xl border border-amber/30 bg-amber/10 px-4 py-3 text-[12px] leading-relaxed text-amber">
          {t("new.noAiPrefix")}{" "}
          <Link to="/settings" className="underline underline-offset-4">
            {t("new.noAiLink")}
          </Link>{" "}
          {t("new.noAiSuffix")}
        </div>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-[1.25fr_0.85fr]">
        <section className="panel p-6 sm:p-7">
          <Segmented
            value={mode}
            onChange={(value) => {
              setMode(value);
              setLocalError("");
            }}
            options={[
              { value: "file", label: t("new.mode.file"), hint: t("new.mode.fileHint") },
              { value: "url", label: t("new.mode.url"), hint: t("new.mode.urlHint") },
            ]}
            className="max-w-xs"
          />

          <div className="mt-6 space-y-5">
            {mode === "file" ? (
              <div
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => setDragging(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setDragging(false);
                  accept(event.dataTransfer.files?.[0] ?? null);
                }}
                className={cn(
                  "relative flex min-h-[190px] flex-col items-center justify-center rounded-2xl border border-dashed px-6 py-10 text-center transition-colors",
                  dragging
                    ? "border-amber/60 bg-amber/[0.04]"
                    : "border-line bg-ink/40 hover:border-dim",
                )}
              >
                <input
                  ref={inputRef}
                  type="file"
                  accept="video/*,.mkv,.ts"
                  className="sr-only"
                  onChange={(event) => accept(event.target.files?.[0] ?? null)}
                />
                {file ? (
                  <>
                    <span className="grid h-11 w-11 place-items-center rounded-full border border-line bg-raised text-amber">
                      <FileVideo size={18} />
                    </span>
                    <p className="mt-4 max-w-full truncate text-sm font-medium text-text">
                      {file.name}
                    </p>
                    <p className="mono-num mt-1 text-[11px] text-dim">{fileSize(file.size)}</p>
                    <div className="mt-4 flex gap-2">
                      <Button size="sm" variant="secondary" onClick={() => inputRef.current?.click()}>
                        {t("new.replace")}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setFile(null)}>
                        <X size={13} /> {t("new.remove")}
                      </Button>
                    </div>
                  </>
                ) : (
                  <>
                    <span className="grid h-11 w-11 place-items-center rounded-full border border-line bg-raised text-muted">
                      <UploadCloud size={18} />
                    </span>
                    <p className="mt-4 text-sm text-text">{t("new.drop.title")}</p>
                    <p className="mt-1 text-[11px] text-dim">
                      {t("new.drop.or")}{" "}
                      <button
                        type="button"
                        className="text-amber underline-offset-4 hover:underline"
                        onClick={() => inputRef.current?.click()}
                      >
                        {t("new.drop.browse")}
                      </button>
                    </p>
                    <p className="mt-4 max-w-xs text-[10.5px] leading-relaxed text-dim">
                      {t("new.drop.note")}
                    </p>
                  </>
                )}
              </div>
            ) : (
              <div className="rounded-2xl border border-line bg-ink/40 p-5">
                <div className="flex items-center gap-2 text-[11px] text-muted">
                  <Link2 size={14} className="text-amber" /> {t("new.url.heading")}
                </div>
                <Input
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  placeholder={t("new.url.placeholder")}
                  className="mt-3"
                  disabled={!urlAllowed}
                />
                <p className="mt-3 text-[11px] leading-relaxed text-dim">
                  {urlAllowed ? t("new.url.allowed") : t("new.url.disabled")}
                </p>
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2">
              <label className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">{t("new.titleLabel")}</span>
                <Input
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder={t("new.titlePlaceholder")}
                />
              </label>
              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">
                  {t("new.languageLabel")}
                </span>
                <Select
                  value={language}
                  onValueChange={setLanguage}
                  options={languages}
                  ariaLabel={t("new.languageLabel")}
                />
              </div>
            </div>

            {localError || mutation.isError ? (
              <ErrorBox message={localError || (mutation.error as Error).message} />
            ) : null}

            <div className="flex flex-wrap items-center gap-4 pt-1">
              <Button
                variant="primary"
                size="lg"
                onClick={submit}
                disabled={mutation.isPending || (mode === "url" && !urlAllowed)}
              >
                {mutation.isPending ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <UploadCloud size={15} />
                )}
                {mutation.isPending ? t("new.submitting") : t("new.submit")}
              </Button>
              <p className="text-[11px] text-dim">{t("new.asyncNote")}</p>
            </div>
          </div>
        </section>

        <aside className="space-y-4">
          <div className="panel p-6">
            <p className="eyebrow">{t("new.steps.eyebrow")}</p>
            <ol className="mt-5 space-y-4">
              {STEP_IDS.map((id, index) => (
                <li key={id} className="flex gap-3">
                  <span className="mono-num mt-0.5 text-[10px] text-amber/80">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div>
                    <p className="text-[13px] font-medium text-text">{t(`new.${id}.label`)}</p>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-dim">
                      {t(`new.${id}.detail`)}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </div>

          <div className="rounded-[18px] border border-line-soft bg-panel/50 p-5">
            <p className="eyebrow">{t("new.not.eyebrow")}</p>
            <p className="mt-3 text-[11.5px] leading-relaxed text-dim">{t("new.not.body")}</p>
          </div>
        </aside>
      </div>
    </div>
  );
}
