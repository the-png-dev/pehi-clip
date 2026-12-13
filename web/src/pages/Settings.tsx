import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  CheckCircle2,
  Cpu,
  Database,
  Loader2,
  RefreshCw,
  Sparkles,
  Subtitles,
  Terminal,
} from "lucide-react";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";

import { ErrorBox, PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Skeleton } from "../components/ui/progress";
import { Select } from "../components/ui/select";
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

function Card({
  icon,
  title,
  hint,
  children,
  className,
}: {
  icon: ReactNode;
  title: string;
  hint?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("panel p-5", className)}>
      <div className="flex items-start gap-3">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-line bg-raised text-amber">
          {icon}
        </span>
        <div>
          <h2 className="text-[14px] font-medium text-text">{title}</h2>
          {hint ? <p className="mt-0.5 text-[11px] leading-relaxed text-dim">{hint}</p> : null}
        </div>
      </div>
      <div className="mt-4">{children}</div>
    </section>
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
          ? {
              ok: true,
              text: "Configuration enregistrée. Elle s'appliquera à la prochaine analyse.",
            }
          : { ok: false, text: result.ai.error || "Configuration incomplète." },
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
          ? `Connexion acceptée — ${result.provider} / ${result.model}`
          : result.detail || "Connexion refusée.",
      }),
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const listModels = useMutation({
    mutationFn: () => api.aiModels(payload()),
    onSuccess: (result) => {
      setModels(result.models);
      setFeedback({
        ok: true,
        text: `${result.models.length} modèle(s) trouvé(s) chez ${result.provider}.`,
      });
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const reset = useMutation({
    mutationFn: () => api.resetAi(),
    onSuccess: () => {
      setFeedback({ ok: true, text: "Configuration du .env restaurée." });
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
        text: "Clé supprimée. L'analyse restera bloquée jusqu'à une nouvelle clé.",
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
      title="Intelligence"
      hint="Fournisseur, modèle et clé API — modifiables sans redémarrer."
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
          {ai.configured ? "Configuration complète" : "Configuration incomplète"}
        </span>
        <span className="text-dim">
          Source : {ai.source === "database" ? "application" : ".env"}
        </span>
        {ai.api_key_set ? (
          <span className="mono-num text-dim">clé {ai.api_key_hint}</span>
        ) : null}
      </div>

      {ai.error ? (
        <div className="mt-3">
          <ErrorBox message={ai.error} />
        </div>
      ) : null}

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <div className="space-y-2">
          <span className="text-[13px] font-medium text-text/90">Fournisseur</span>
          <Select
            value={form.provider}
            onValueChange={changeProvider}
            options={ai.providers.map((item) => ({ value: item.id, label: item.label }))}
            ariaLabel="Fournisseur d'IA"
          />
          {isCustom ? (
            <p className="text-[10.5px] leading-relaxed text-dim">
              N'importe quel endpoint OpenAI-compatible : OpenRouter, Groq, Ollama,
              LM Studio, vLLM…
            </p>
          ) : null}
        </div>

        {!isMock ? (
          <div className="space-y-2">
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-[13px] font-medium text-text/90">Modèle</span>
              <button
                type="button"
                onClick={() => listModels.mutate()}
                disabled={listModels.isPending}
                className="text-[10.5px] text-amber underline-offset-4 hover:underline disabled:opacity-50"
              >
                {listModels.isPending ? "Chargement…" : "Charger les modèles"}
              </button>
            </div>
            <Input
              list="ai-model-options"
              value={form.model}
              onChange={(event) =>
                setForm((current) => ({ ...current, model: event.target.value }))
              }
              placeholder={provider?.default_model || "ex. deepseek-chat"}
              autoComplete="off"
            />
            <datalist id="ai-model-options">
              {models.map((model) => (
                <option key={model} value={model} />
              ))}
            </datalist>
            {models.length > 0 ? (
              <p className="text-[10px] text-dim">
                {models.length} modèle(s) disponibles dans la liste.
              </p>
            ) : null}
          </div>
        ) : null}

        {isCustom ? (
          <label className="space-y-2 sm:col-span-2">
            <span className="text-[13px] font-medium text-text/90">URL de base</span>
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
              <span className="text-[13px] font-medium text-text/90">Clé API</span>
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
                  {confirmClear ? "Confirmer la suppression" : "Supprimer la clé"}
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
                  ? `Clé enregistrée (${ai.api_key_hint}) — laisser vide pour la conserver`
                  : provider?.key_required
                    ? "sk-…"
                    : "optionnelle pour un endpoint local"
              }
            />
            <p className="text-[10px] leading-relaxed text-dim">
              Stockée localement dans data/pehi.sqlite, jamais renvoyée par l'API.
            </p>
          </div>
        ) : (
          <p className="text-[11px] leading-relaxed text-dim sm:col-span-2">
            Mode hors-ligne : analyse heuristique locale, aucun appel réseau ni clé.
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
          Enregistrer
        </Button>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => test.mutate()}
          disabled={test.isPending}
        >
          {test.isPending ? <Loader2 size={13} className="animate-spin" /> : null}
          Tester la connexion
        </Button>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => reset.mutate()}
          disabled={reset.isPending}
        >
          Revenir au .env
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
        Une configuration enregistrée ici remplace celle du .env. Elle est lue au
        début de chaque analyse : pas besoin de redémarrer le serveur.
        {provider?.id === "opencode-go"
          ? " OpenCode Go facture les tokens de raisonnement : le client les désactive (reasoning_effort: none)."
          : ""}
      </p>
    </Card>
  );
}

export default function SettingsPage() {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  const doctor = useQuery({ queryKey: ["doctor"], queryFn: () => api.doctor() });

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

  return (
    <div className="space-y-7">
      <PageHeader
        eyebrow="Réglages"
        title="Ce qui fait tourner le studio."
        subtitle="Tout est local, sauf l'analyse sémantique. Les clés restent sur la machine : .env ou stockage local, jamais dans le code."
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
            Vérifier maintenant
          </Button>
        }
      />

      {recheck.isError ? <ErrorBox message={(recheck.error as Error).message} /> : null}

      <div className="grid gap-4 md:grid-cols-2">
        <AiConfigCard ai={data.ai} />

        <Card
          icon={<Subtitles size={15} />}
          title="Transcription"
          hint="Whisper tourne en local, sans envoi d'audio."
        >
          <Row label="Modèle" value={data.whisper.model} />
          <Row label="Device" value={`${data.whisper.device} · ${data.whisper.compute_type}`} />
          <Row
            label="Téléchargé"
            value={
              data.whisper.downloaded
                ? `oui — ${data.whisper.size_mb} Mo`
                : "au premier usage"
            }
          />
          <Row label="Cache" value="par empreinte du fichier" />
          <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
            Pour changer de modèle, modifie WHISPER_MODEL dans .env puis relance
            l'API. `small` est le compromis retenu sur ce Mac ; `medium` améliore le
            français mais double le temps.
          </p>
        </Card>

        <Card
          icon={<Cpu size={15} />}
          title="Montage"
          hint="Une seule passe ffmpeg par clip."
        >
          <Row label="Formats" value={data.aspects.join(" · ")} />
          <Row label="Durée" value={`${data.clip_min_s} – ${data.clip_max_s} s`} />
          <Row
            label="Sous-titres"
            value={
              data.subtitle_presets_detail?.length
                ? data.subtitle_presets_detail.map((preset) => preset.label).join(" · ")
                : data.subtitle_presets.join(" · ")
            }
          />
          <Row label="Police" value={data.defaults.font} />
          <Row label="Passages max" value={String(data.max_moments)} />
          <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
            Le recadrage `auto` détecte le visage (OpenCV) et lisse la trajectoire ;
            sans visage, l'image entière reste visible sur un fond flou.
          </p>
        </Card>

        <Card
          icon={<Database size={15} />}
          title="Diagnostic"
          hint="ffmpeg, IA, Whisper et espace disque."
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
          title="Commandes utiles"
          hint="Le même moteur, sans passer par l'interface."
        >
          <div className="space-y-2 font-mono text-[11px] leading-relaxed text-muted">
            {[
              ["uv run pehi serve", "API + worker + build React"],
              ["uv run pehi work", "worker seul, si l'API tourne ailleurs"],
              ["uv run pehi analyze <vidéo>", "pipeline complet en ligne de commande"],
              ["uv run pehi render <projet> --all", "monter tous les passages"],
              ["uv run pehi doctor", "diagnostic sans navigateur"],
              ["cd web && npm run dev", "interface en mode développement"],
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
          title="Données locales"
          hint="Rien ne quitte la machine sauf la transcription envoyée au modèle."
        >
          <Row label="Dossier" value={data.data_dir} />
          <Row label="Base" value="data/pehi.sqlite (WAL)" />
          <Row label="Médias" value="data/media · data/clips" />
          <Row label="Caches" value="transcriptions, posters" />
          <p className="mt-3 text-[10.5px] leading-relaxed text-dim">
            `uv run pehi clean` vide les caches. `--all` supprime aussi les vidéos et
            clips, sans toucher à la base.
          </p>
        </Card>
      </div>
    </div>
  );
}
