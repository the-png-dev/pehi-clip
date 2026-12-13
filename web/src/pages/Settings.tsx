import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  Database,
  Languages,
  Loader2,
  Music2,
  RefreshCw,
  Sparkles,
  Subtitles,
  Terminal,
  Youtube,
} from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { LanguageSwitcher } from "../components/LanguageSwitcher";
import { OAuthCard } from "../components/OAuthCard";
import { ErrorBox, PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui/button";
import { Card } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Skeleton } from "../components/ui/progress";
import { Select } from "../components/ui/select";
import { useI18n } from "../i18n";
import { api, type AiPatch, type AiSettings, type DoctorPayload } from "../lib/api";
import { cn } from "../lib/cn";

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b border-line-soft py-2.5 last:border-0">
      <span className="text-[11.5px] text-dim">{label}</span>
      <span className="mono-num max-w-[60%] truncate text-right text-[11.5px] text-text">
        {value}
      </span>
    </div>
  );
}

interface AiForm {
  provider: string;
  model: string;
  base_url: string;
  api_key: string;
  clear_key: boolean;
}

function fromAi(ai: AiSettings): AiForm {
  return {
    provider: ai.provider,
    model: ai.model,
    base_url: ai.base_url,
    api_key: "",
    clear_key: false,
  };
}

function AiConfigCard({ ai }: { ai: AiSettings }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<AiForm>(() => fromAi(ai));
  const [models, setModels] = useState<string[]>([]);
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);

  const signature = `${ai.provider}|${ai.model}|${ai.base_url}|${ai.api_key_set}|${ai.source}`;
  useEffect(() => {
    setForm(fromAi(ai));
    setModels([]);
    setConfirmClear(false);
    // On resynchronise uniquement quand la configuration enregistrée change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature]);

  const provider = ai.providers.find((item) => item.id === form.provider);
  const isMock = form.provider === "mock";
  const isCustom = form.provider === "custom";
  const providerLabel = (item: AiSettings["providers"][number]) => {
    const key = `settings.provider.${item.id}`;
    const value = t(key);
    return value === key ? item.label : value;
  };

  const payload = (): AiPatch => ({
    provider: form.provider,
    model: isMock ? "" : form.model.trim(),
    base_url: isCustom ? form.base_url.trim() : "",
    ...(form.api_key.trim() ? { api_key: form.api_key.trim() } : {}),
    ...(form.clear_key ? { clear_api_key: true } : {}),
  });

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["settings"] });
    void queryClient.invalidateQueries({ queryKey: ["doctor"] });
  };

  const save = useMutation({
    mutationFn: () => api.updateAi(payload()),
    onSuccess: (result) => {
      setFeedback(
        result.ai.configured
          ? { ok: true, text: t("settings.ai.feedback.saved") }
          : {
              ok: false,
              text: result.ai.error || t("settings.ai.feedback.incomplete"),
            },
      );
      setForm((current) => ({ ...current, api_key: "", clear_key: false }));
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const test = useMutation({
    mutationFn: () => api.testAi(payload()),
    onSuccess: (result) =>
      setFeedback({
        ok: result.ok,
        text: result.ok
          ? t("settings.ai.feedback.testOk", {
              provider: result.provider,
              model: result.model,
            })
          : result.detail || t("settings.ai.feedback.testRefused"),
      }),
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const listModels = useMutation({
    mutationFn: () => api.aiModels(payload()),
    onSuccess: (result) => {
      setModels(result.models);
      setFeedback({
        ok: true,
        text: t(
          result.models.length === 1
            ? "settings.ai.feedback.modelsOne"
            : "settings.ai.feedback.modelsMany",
          { n: result.models.length, provider: result.provider },
        ),
      });
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const reset = useMutation({
    mutationFn: () => api.resetAi(),
    onSuccess: () => {
      setFeedback({ ok: true, text: t("settings.ai.feedback.reset") });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const clearKey = useMutation({
    mutationFn: () =>
      api.updateAi({ ...payload(), api_key: null, clear_api_key: true }),
    onSuccess: () => {
      setConfirmClear(false);
      setFeedback({
        ok: false,
        text: t("settings.ai.feedback.keyDeleted"),
      });
      refresh();
    },
    onError: (error) => {
      setConfirmClear(false);
      setFeedback({ ok: false, text: (error as Error).message });
    },
  });

  const changeProvider = (id: string) => {
    const meta = ai.providers.find((item) => item.id === id);
    setForm({
      provider: id,
      model: meta?.default_model ?? "",
      base_url: meta?.default_base_url ?? "",
      api_key: "",
      clear_key: false,
    });
    setModels([]);
    setFeedback(null);
  };

  return (
    <Card
      icon={<Sparkles size={15} />}
      title={t("settings.ai.title")}
      hint={t("settings.ai.hint")}
      className="md:col-span-2"
    >
      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1",
            ai.configured
              ? "border-mint/30 bg-mint/10 text-mint"
              : "border-coral/30 bg-coral/10 text-coral",
          )}
        >
          <span className="h-1.5 w-1.5 rounded-full bg-current" />
          {ai.configured ? t("settings.ai.configured") : t("settings.ai.incomplete")}
        </span>
        <span className="text-dim">
          {t("settings.ai.source", {
            source:
              ai.source === "database"
                ? t("settings.ai.sourceApp")
                : t("settings.ai.sourceEnv"),
          })}
        </span>
        {ai.api_key_set ? (
          <span className="mono-num text-dim">
            {t("settings.ai.key", { hint: ai.api_key_hint })}
          </span>
        ) : null}
      </div>

      {ai.error ? (
        <div className="mt-3">
          <ErrorBox message={ai.error} />
        </div>
      ) : null}

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <span className="text-[13px] font-medium text-text/90">
            {t("settings.ai.provider")}
          </span>
          <Select
            value={form.provider}
            onValueChange={changeProvider}
            options={ai.providers.map((item) => ({ value: item.id, label: providerLabel(item) }))}
            ariaLabel={t("settings.ai.provider")}
          />
          {isCustom ? (
            <p className="text-[10.5px] leading-relaxed text-dim">
              {t("settings.ai.providerHint")}
            </p>
          ) : null}
        </div>

        {!isMock ? (
          <div className="space-y-2">
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-[13px] font-medium text-text/90">
                {t("settings.ai.model")}
              </span>
              <button
                type="button"
                onClick={() => listModels.mutate()}
                disabled={listModels.isPending}
                className="text-[10.5px] text-amber underline-offset-4 hover:underline disabled:opacity-50"
              >
                {listModels.isPending ? t("settings.ai.loading") : t("settings.ai.loadModels")}
              </button>
            </div>
            <Input
              list="ai-model-options"
              value={form.model}
              onChange={(event) =>
                setForm((current) => ({ ...current, model: event.target.value }))
              }
              placeholder={provider?.default_model || t("settings.ai.modelPlaceholder")}
              autoComplete="off"
            />
            <datalist id="ai-model-options">
              {models.map((model) => (
                <option key={model} value={model} />
              ))}
            </datalist>
            {models.length > 0 ? (
              <p className="text-[10px] text-dim">
                {t(
                  models.length === 1
                    ? "settings.ai.modelsFoundOne"
                    : "settings.ai.modelsFoundMany",
                  { n: models.length },
                )}
              </p>
            ) : null}
          </div>
        ) : null}

        {isCustom ? (
          <label className="space-y-2 sm:col-span-2">
            <span className="text-[13px] font-medium text-text/90">
              {t("settings.ai.baseUrl")}
            </span>
            <Input
              value={form.base_url}
              onChange={(event) =>
                setForm((current) => ({ ...current, base_url: event.target.value }))
              }
              placeholder="https://openrouter.ai/api/v1"
              autoComplete="off"
            />
          </label>
        ) : null}

        {!isMock ? (
          <div className="space-y-2 sm:col-span-2">
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-[13px] font-medium text-text/90">
                {t("settings.ai.apiKey")}
              </span>
              {ai.api_key_set ? (
                <button
                  type="button"
                  onClick={() =>
                    confirmClear ? clearKey.mutate() : setConfirmClear(true)
                  }
                  disabled={clearKey.isPending}
                  className={cn(
                    "text-[10.5px] underline-offset-4 hover:underline disabled:opacity-50",
                    confirmClear ? "text-coral" : "text-dim",
                  )}
                >
                  {confirmClear
                    ? t("settings.ai.confirmDelete")
                    : t("settings.ai.deleteKey")}
                </button>
              ) : null}
            </div>
            <Input
              type="password"
              value={form.api_key}
              autoComplete="off"
              onChange={(event) =>
                setForm((current) => ({
                  ...current,
                  api_key: event.target.value,
                  clear_key: false,
                }))
              }
              placeholder={
                ai.api_key_set
                  ? t("settings.ai.keyStored", { hint: ai.api_key_hint })
                  : provider?.key_required
                    ? t("settings.ai.keyPlaceholder")
                    : t("settings.ai.keyOptional")
              }
            />
            <p className="text-[10px] leading-relaxed text-dim">{t("settings.ai.keyNote")}</p>
          </div>
        ) : (
          <p className="text-[11px] leading-relaxed text-dim sm:col-span-2">
            {t("settings.ai.offline")}
          </p>
        )}
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <Button
          variant="primary"
          size="sm"
          onClick={() => save.mutate()}
          disabled={save.isPending || !form.provider}
        >
          {save.isPending ? <Loader2 size={13} className="animate-spin" /> : null}
          {t("settings.ai.save")}
        </Button>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => test.mutate()}
          disabled={test.isPending}
        >
          {test.isPending ? <Loader2 size={13} className="animate-spin" /> : null}
          {t("settings.ai.test")}
        </Button>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => reset.mutate()}
          disabled={reset.isPending}
        >
          {t("settings.ai.reset")}
        </Button>
      </div>

      {feedback ? (
        <p
          className={cn(
            "mt-3 text-[11px] leading-relaxed",
            feedback.ok ? "text-mint" : "text-coral",
          )}
        >
          {feedback.text}
        </p>
      ) : null}

      <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
        {t("settings.ai.note")}
        {provider?.id === "opencode-go" ? t("settings.ai.opencodeNote") : ""}
      </p>
    </Card>
  );
}

export default function SettingsPage() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  const doctor = useQuery({ queryKey: ["doctor"], queryFn: () => api.doctor() });
  const [searchParams, setSearchParams] = useSearchParams();
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    const source = searchParams.get("youtube")
      ? { platform: "YouTube", state: searchParams.get("youtube") }
      : searchParams.get("tiktok")
        ? { platform: "TikTok", state: searchParams.get("tiktok") }
        : null;
    if (!source) return;
    const channel = searchParams.get("channel");
    const message = searchParams.get("message");
    setNotice(
      source.state === "connected"
        ? {
            ok: true,
            text: t("settings.notice.connected", {
              platform: source.platform,
              account: channel ? ` — ${channel}` : "",
            }),
          }
        : {
            ok: false,
            text: message || t("settings.notice.interrupted", { platform: source.platform }),
          },
    );
    const next = new URLSearchParams(searchParams);
    next.delete("youtube");
    next.delete("tiktok");
    next.delete("message");
    next.delete("channel");
    setSearchParams(next, { replace: true });
  }, [searchParams, setSearchParams, t]);

  const recheck = useMutation({
    mutationFn: () => api.doctor(true),
    onSuccess: (data) => {
      queryClient.setQueryData<DoctorPayload>(["doctor"], data);
    },
  });

  if (settings.isPending) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-20 w-full" />
        <div className="grid gap-4 md:grid-cols-2">
          <Skeleton className="h-64" />
          <Skeleton className="h-64" />
        </div>
      </div>
    );
  }

  if (settings.isError) {
    return <ErrorBox message={(settings.error as Error).message} />;
  }

  const data = settings.data;
  const checks = doctor.data?.checks ?? [];

  const presetLabels = data.subtitle_presets_detail?.length
    ? data.subtitle_presets_detail.map((preset) => {
        const key = `preset.${preset.id}.label`;
        const value = t(key);
        return value === key ? preset.label : value;
      })
    : data.subtitle_presets;

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow={t("settings.eyebrow")}
        title={t("settings.title")}
        subtitle={t("settings.subtitle")}
        actions={
          <Button
            variant="secondary"
            size="sm"
            onClick={() => recheck.mutate()}
            disabled={recheck.isPending}
          >
            {recheck.isPending ? (
              <Loader2 size={13} className="animate-spin" />
            ) : (
              <RefreshCw size={13} />
            )}
            {t("settings.check")}
          </Button>
        }
      />

      {recheck.isError ? <ErrorBox message={(recheck.error as Error).message} /> : null}

      {notice ? (
        <p
          className={cn(
            "text-[12px] leading-relaxed",
            notice.ok ? "text-mint" : "text-coral",
          )}
        >
          {notice.text}
        </p>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2">
        <Card
          icon={<Languages size={15} />}
          title={t("settings.language.title")}
          hint={t("settings.language.hint")}
          className="md:col-span-2"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-[13px] text-muted">{t("settings.language.label")}</span>
            <LanguageSwitcher />
          </div>
          <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
            {t("settings.language.note")}
          </p>
        </Card>

        <AiConfigCard ai={data.ai} />

        <OAuthCard
          icon={<Youtube size={15} />}
          title={t("oauth.youtube.title")}
          hint={t("oauth.youtube.hint")}
          settings={data.publications.youtube}
          connectName="YouTube"
          idLabel={t("oauth.youtube.idLabel")}
          idPlaceholder={t("oauth.youtube.idPlaceholder")}
          secretPlaceholder={t("oauth.youtube.secretPlaceholder")}
          redirectHint={t("oauth.youtube.redirectHint")}
          note={t("oauth.youtube.note")}
          onSave={(body) => api.updateYoutube(body)}
          onReset={(forget) => api.resetYoutube(forget)}
          onAuthUrl={api.youtubeAuthUrl}
        />

        <OAuthCard
          icon={<Music2 size={15} />}
          title={t("oauth.tiktok.title")}
          hint={t("oauth.tiktok.hint")}
          settings={data.publications.tiktok}
          connectName="TikTok"
          idLabel={t("oauth.tiktok.idLabel")}
          idPlaceholder={t("oauth.tiktok.idPlaceholder")}
          secretPlaceholder={t("oauth.tiktok.secretPlaceholder")}
          redirectHint={t("oauth.tiktok.redirectHint")}
          note={t("oauth.tiktok.note")}
          onSave={(body) =>
            api.updateTiktok({
              client_key: body.client_id,
              client_secret: body.client_secret,
            })
          }
          onReset={(forget) => api.resetTiktok(forget)}
          onAuthUrl={api.tiktokAuthUrl}
        />

        <Card
          icon={<Subtitles size={15} />}
          title={t("settings.whisper.title")}
          hint={t("settings.whisper.hint")}
        >
          <Row label={t("settings.whisper.model")} value={data.whisper.model} />
          <Row
            label={t("settings.whisper.device")}
            value={`${data.whisper.device} · ${data.whisper.compute_type}`}
          />
          <Row
            label={t("settings.whisper.downloaded")}
            value={
              data.whisper.downloaded
                ? t("settings.whisper.downloadedYes", { size: data.whisper.size_mb })
                : t("settings.whisper.firstUse")
            }
          />
          <Row label={t("settings.whisper.cache")} value={t("settings.whisper.cacheValue")} />
          <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
            {t("settings.whisper.note")}
          </p>
        </Card>

        <Card
          icon={<Cpu size={15} />}
          title={t("settings.edit.title")}
          hint={t("settings.edit.hint")}
        >
          <Row label={t("settings.edit.formats")} value={data.aspects.join(" · ")} />
          <Row
            label={t("settings.edit.duration")}
            value={`${data.clip_min_s} – ${data.clip_max_s} s`}
          />
          <Row label={t("settings.edit.subtitles")} value={presetLabels.join(" · ")} />
          <Row label={t("settings.edit.font")} value={data.defaults.font} />
          <Row label={t("settings.edit.maxMoments")} value={String(data.max_moments)} />
          <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
            {t("settings.edit.note")}
          </p>
        </Card>

        <Card
          icon={<Database size={15} />}
          title={t("settings.diagnostic.title")}
          hint={t("settings.diagnostic.hint")}
        >
          {doctor.isPending ? (
            <div className="space-y-2">
              <Skeleton className="h-8" />
              <Skeleton className="h-8" />
              <Skeleton className="h-8" />
            </div>
          ) : (
            <ul className="space-y-2">
              {checks.map((check) => (
                <li key={check.label} className="flex items-start gap-2.5">
                  {check.ok ? (
                    <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-mint" />
                  ) : (
                    <AlertCircle size={14} className="mt-0.5 shrink-0 text-coral" />
                  )}
                  <div className="min-w-0">
                    <p className="text-[11.5px] text-text">{check.label}</p>
                    <p className="mono-num truncate text-[10px] text-dim">{check.detail}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="grid gap-4 md:grid-cols-[1.2fr_0.8fr]">
        <Card
          icon={<Terminal size={15} />}
          title={t("settings.commands.title")}
          hint={t("settings.commands.hint")}
        >
          <div className="space-y-2 font-mono text-[11px] leading-relaxed text-muted">
            {[
              ["uv run pehi serve", t("settings.commands.serve")],
              ["uv run pehi work", t("settings.commands.work")],
              ["uv run pehi analyze <video>", t("settings.commands.analyze")],
              ["uv run pehi render <project> --all", t("settings.commands.render")],
              ["uv run pehi doctor", t("settings.commands.doctor")],
              ["cd web && npm run dev", t("settings.commands.dev")],
            ].map(([command, detail]) => (
              <div key={command} className="rounded-lg border border-line-soft bg-ink/60 px-3 py-2">
                <p className="text-text">{command}</p>
                <p className="mt-0.5 font-sans text-[10px] text-dim">{detail}</p>
              </div>
            ))}
          </div>
        </Card>

        <Card
          icon={<Database size={15} />}
          title={t("settings.data.title")}
          hint={t("settings.data.hint")}
        >
          <Row label={t("settings.data.folder")} value={data.data_dir} />
          <Row label={t("settings.data.database")} value={t("settings.data.databaseValue")} />
          <Row label={t("settings.data.media")} value={t("settings.data.mediaValue")} />
          <Row label={t("settings.data.caches")} value={t("settings.data.cachesValue")} />
          <p className="mt-3 text-[10.5px] leading-relaxed text-dim">{t("settings.data.note")}</p>
        </Card>
      </div>
    </div>
  );
}
