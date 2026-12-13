import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";

import { type OAuthSettings } from "../lib/api";
import { cn } from "../lib/cn";
import { Card } from "./ui/card";
import { Button } from "./ui/button";
import { Input } from "./ui/input";

export function OAuthCard({
  icon,
  title,
  hint,
  settings,
  idLabel,
  idPlaceholder,
  secretPlaceholder,
  redirectHint,
  note,
  onSave,
  onReset,
  onAuthUrl,
}: {
  icon: ReactNode;
  title: string;
  hint: string;
  settings: OAuthSettings;
  idLabel: string;
  idPlaceholder: string;
  secretPlaceholder: string;
  redirectHint: string;
  note: ReactNode;
  onSave: (body: { client_id: string; client_secret?: string }) => Promise<unknown>;
  onReset: (forget: boolean) => Promise<unknown>;
  onAuthUrl: () => Promise<{ url: string }>;
}) {
  const queryClient = useQueryClient();
  const [clientId, setClientId] = useState(settings.client_id);
  const [secret, setSecret] = useState("");
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const signature = `${settings.client_id}|${settings.client_secret_set}|${settings.source}|${settings.connected}|${settings.account}`;
  useEffect(() => {
    setClientId(settings.client_id);
    setSecret("");
    // On resynchronise uniquement quand la connexion enregistrée change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature]);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["settings"] });
  };

  const save = useMutation({
    mutationFn: () =>
      onSave({
        client_id: clientId.trim(),
        client_secret: secret.trim() || undefined,
      }),
    onSuccess: () => {
      setSecret("");
      setFeedback({ ok: true, text: "Client OAuth enregistré." });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const connect = useMutation({
    mutationFn: onAuthUrl,
    onSuccess: (result) => {
      window.location.href = result.url;
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const disconnect = useMutation({
    mutationFn: () => onReset(false),
    onSuccess: () => {
      setFeedback({ ok: true, text: "Compte déconnecté." });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const forget = useMutation({
    mutationFn: () => onReset(true),
    onSuccess: () => {
      setFeedback({ ok: true, text: "Client OAuth oublié — retour aux valeurs du .env." });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  return (
    <Card icon={icon} title={title} hint={hint} className="md:col-span-2">
      <div className="flex flex-wrap items-center gap-2 text-[11px]">
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1",
            settings.configured
              ? "border-mint/30 bg-mint/10 text-mint"
              : "border-coral/30 bg-coral/10 text-coral",
          )}
        >
          <span className="h-1.5 w-1.5 rounded-full bg-current" />
          {settings.configured ? "Client OAuth renseigné" : "Client OAuth manquant"}
        </span>
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1",
            settings.connected
              ? "border-mint/30 bg-mint/10 text-mint"
              : "border-line bg-raised text-muted",
          )}
        >
          <span className="h-1.5 w-1.5 rounded-full bg-current" />
          {settings.connected
            ? `Compte connecté${settings.account ? ` — ${settings.account}` : ""}`
            : "Aucun compte connecté"}
        </span>
        <span className="text-dim">
          Source : {settings.source === "database" ? "application" : ".env"}
        </span>
      </div>

      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <label className="space-y-2">
          <span className="text-[13px] font-medium text-text/90">{idLabel}</span>
          <Input
            value={clientId}
            onChange={(event) => setClientId(event.target.value)}
            placeholder={idPlaceholder}
            autoComplete="off"
          />
        </label>
        <label className="space-y-2">
          <span className="text-[13px] font-medium text-text/90">Secret client</span>
          <Input
            type="password"
            value={secret}
            onChange={(event) => setSecret(event.target.value)}
            placeholder={
              settings.client_secret_set
                ? `Secret enregistré (${settings.client_secret_hint}) — laisser vide pour conserver`
                : secretPlaceholder
            }
            autoComplete="off"
          />
        </label>
        <label className="space-y-2 sm:col-span-2">
          <span className="text-[13px] font-medium text-text/90">
            URI de redirection autorisée
          </span>
          <Input
            readOnly
            value={settings.redirect_uri}
            onFocus={(event) => event.currentTarget.select()}
            className="mono-num text-[11px]"
          />
          <span className="block text-[10px] leading-relaxed text-dim">{redirectHint}</span>
        </label>
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2">
        <Button
          variant="primary"
          size="sm"
          onClick={() => save.mutate()}
          disabled={save.isPending || !clientId.trim()}
        >
          {save.isPending ? <Loader2 size={13} className="animate-spin" /> : null}
          Enregistrer
        </Button>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => connect.mutate()}
          disabled={!settings.configured || connect.isPending}
        >
          {connect.isPending ? <Loader2 size={13} className="animate-spin" /> : null}
          Connecter {title.replace("Publication ", "")}
        </Button>
        {settings.connected ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => disconnect.mutate()}
            disabled={disconnect.isPending}
          >
            Déconnecter
          </Button>
        ) : null}
        {settings.source === "database" ? (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => forget.mutate()}
            disabled={forget.isPending}
          >
            Revenir au .env
          </Button>
        ) : null}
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

      <p className="mt-3 text-[10.5px] leading-relaxed text-dim">{note}</p>
    </Card>
  );
}
