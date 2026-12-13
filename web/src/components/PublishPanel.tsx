import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Loader2, Music2, RotateCcw, Youtube } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";

import {
  api,
  type Clip,
  type Publication,
  type PublicationPlatform,
} from "../lib/api";
import { cn } from "../lib/cn";
import {
  canCancelPublication,
  isPublicationActive,
  PLATFORM_LABEL,
} from "../lib/publications";
import { StatusPill } from "./StatusPill";
import { Button } from "./ui/button";
import { Field, Input, Textarea } from "./ui/input";
import { Segmented } from "./ui/segmented";
import { Select } from "./ui/select";

type Mode = "schedule" | "now";
type Delivery = "direct" | "draft";
type YoutubePrivacy = "public" | "unlisted" | "private";
type TiktokPrivacy = "public" | "friends" | "private";

const YOUTUBE_PRIVACY: { value: YoutubePrivacy; label: string }[] = [
  { value: "public", label: "Publique" },
  { value: "unlisted", label: "Non répertoriée" },
  { value: "private", label: "Privée" },
];

const TIKTOK_PRIVACY: { value: TiktokPrivacy; label: string }[] = [
  { value: "public", label: "Publique" },
  { value: "friends", label: "Amis" },
  { value: "private", label: "Privée (soi-même)" },
];

function defaultWhen(): string {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  date.setHours(18, 0, 0, 0);
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`;
}

function formatWhen(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function timingHint(platform: PublicationPlatform, mode: Mode, delivery: Delivery): string {
  if (platform === "youtube") {
    return mode === "schedule"
      ? "La vidéo est envoyée en privé dès maintenant, puis YouTube la rend publique à l'heure choisie — même si Pehi-Clip est arrêté."
      : "L'envoi démarre immédiatement avec la visibilité choisie.";
  }
  if (mode === "schedule") {
    return delivery === "draft"
      ? "À l'heure choisie, Pehi-Clip dépose le clip dans ta boîte de réception TikTok ; tu finalises la publication dans l'application. Le serveur doit tourner à ce moment-là."
      : "À l'heure choisie, Pehi-Clip envoie et publie le clip sur TikTok. Le serveur doit tourner à ce moment-là.";
  }
  return delivery === "draft"
    ? "Le clip est déposé tout de suite dans ta boîte de réception TikTok, où tu termines la publication."
    : "L'envoi démarre immédiatement. Une application TikTok non auditée ne peut publier qu'en privé (soi-même).";
}

export function PublishPanel({ clip, embedded = false }: { clip: Clip; embedded?: boolean }) {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  const listing = useQuery({
    queryKey: ["publications", clip.id],
    queryFn: () => api.publications({ clip_id: clip.id }),
    refetchInterval: (query) => {
      const items = query.state.data?.publications ?? [];
      return items.some(isPublicationActive) ? 4000 : false;
    },
  });

  const [platform, setPlatform] = useState<PublicationPlatform>("youtube");
  const [title, setTitle] = useState(clip.title);
  const [description, setDescription] = useState("");
  const [tags, setTags] = useState("");
  const [mode, setMode] = useState<Mode>("schedule");
  const [when, setWhen] = useState(defaultWhen);
  const [delivery, setDelivery] = useState<Delivery>("direct");
  const [youtubePrivacy, setYoutubePrivacy] = useState<YoutubePrivacy>("public");
  const [tiktokPrivacy, setTiktokPrivacy] = useState<TiktokPrivacy>("public");
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  const account =
    platform === "youtube"
      ? settings.data?.publications.youtube
      : settings.data?.publications.tiktok;
  const connected = Boolean(account?.connected);
  const items = listing.data?.publications ?? [];
  const busy = items.some((item) => item.platform === platform && isPublicationActive(item));
  const maxTitle = platform === "youtube" ? 100 : 2200;

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: ["publications", clip.id] });
    void queryClient.invalidateQueries({ queryKey: ["publications"] });
    void queryClient.invalidateQueries({ queryKey: ["settings"] });
  };

  const create = useMutation({
    mutationFn: () => {
      if (!title.trim()) throw new Error(platform === "tiktok" ? "légende requise" : "titre requis");
      if (mode === "schedule" && !when) throw new Error("choisissez une date de publication");
      if (platform === "youtube" && title.trim().length > 100) {
        throw new Error("titre YouTube limité à 100 caractères");
      }
      const tagList = tags
        .split(/[,;\n]/)
        .map((tag) => tag.trim())
        .filter(Boolean);
      return api.createPublication({
        clip_id: clip.id,
        platform,
        title: title.trim(),
        description: platform === "youtube" ? description.trim() : "",
        tags: platform === "youtube" ? tagList : [],
        mode,
        publish_at: mode === "schedule" ? new Date(when).toISOString() : null,
        privacy: platform === "youtube" ? youtubePrivacy : tiktokPrivacy,
        delivery: platform === "tiktok" ? delivery : "direct",
      });
    },
    onSuccess: () => {
      const text =
        platform === "youtube"
          ? mode === "schedule"
            ? "Publication programmée : l'envoi démarre maintenant, YouTube publiera à l'heure choisie."
            : "Publication lancée : l'envoi démarre maintenant."
          : mode === "schedule"
            ? "Publication TikTok programmée : Pehi-Clip déclenchera l'envoi à l'heure choisie."
            : "Envoi vers TikTok lancé.";
      setFeedback({ ok: true, text });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const cancel = useMutation({
    mutationFn: (id: string) => api.cancelPublication(id),
    onSuccess: () => {
      setFeedback({ ok: true, text: "Publication annulée." });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const retry = useMutation({
    mutationFn: (id: string) => api.retryPublication(id),
    onSuccess: () => {
      setFeedback({ ok: true, text: "Publication relancée." });
      refresh();
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const connect = useMutation({
    mutationFn: () => (platform === "youtube" ? api.youtubeAuthUrl() : api.tiktokAuthUrl()),
    onSuccess: (result) => {
      window.location.href = result.url;
    },
    onError: (error) => setFeedback({ ok: false, text: (error as Error).message }),
  });

  const changePlatform = (value: PublicationPlatform) => {
    setPlatform(value);
    setFeedback(null);
  };

  const PlatformIcon = platform === "tiktok" ? Music2 : Youtube;

  return (
    <div className={embedded ? "" : "panel p-5"}>
      {embedded ? null : (
        <div className="flex items-start gap-3">
          <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-line bg-raised text-amber">
            <PlatformIcon size={15} />
          </span>
          <div>
            <h2 className="text-[14px] font-medium text-text">
              Publier sur {PLATFORM_LABEL[platform]}
            </h2>
            <p className="mt-0.5 text-[11px] leading-relaxed text-dim">
              {platform === "youtube"
                ? "Envoi unique, titre et description modifiables. Quota par défaut : ≈ 6 clip/jour."
                : "Publication directe ou brouillon dans la boîte de réception TikTok."}
            </p>
          </div>
        </div>
      )}

      <div className={embedded ? "" : "mt-4"}>
        <Segmented
          value={platform}
          options={[
            { value: "youtube", label: "YouTube" },
            { value: "tiktok", label: "TikTok" },
          ]}
          onChange={changePlatform}
        />
      </div>

      {!account?.configured ? (
        <div className="mt-4 rounded-xl border border-line-soft bg-ink/40 p-4 text-[11.5px] leading-relaxed text-dim">
          Les identifiants OAuth {PLATFORM_LABEL[platform]} ne sont pas encore renseignés.{" "}
          <Link to="/settings" className="text-amber underline-offset-4 hover:underline">
            Configurer la publication
          </Link>
        </div>
      ) : !connected ? (
        <div className="mt-4 space-y-3 rounded-xl border border-line-soft bg-ink/40 p-4">
          <p className="text-[11.5px] leading-relaxed text-dim">
            Le client OAuth {PLATFORM_LABEL[platform]} est enregistré, mais aucun compte
            n'est connecté.
          </p>
          <Button
            variant="primary"
            size="sm"
            onClick={() => connect.mutate()}
            disabled={connect.isPending}
          >
            {connect.isPending ? (
              <Loader2 size={13} className="animate-spin" />
            ) : (
              <PlatformIcon size={13} />
            )}
            Connecter {PLATFORM_LABEL[platform]}
          </Button>
        </div>
      ) : (
        <>
          <div className="mt-4 space-y-3">
            <Field
              label={platform === "tiktok" ? "Légende" : "Titre"}
              hint={`${title.length}/${maxTitle}`}
            >
              <Input
                value={title}
                maxLength={maxTitle}
                onChange={(event) => setTitle(event.target.value)}
                placeholder={platform === "tiktok" ? "Légende et #hashtags" : "Titre de la vidéo"}
              />
            </Field>

            {platform === "youtube" ? (
              <>
                <Field label="Description" hint="optionnelle">
                  <Textarea
                    value={description}
                    rows={3}
                    onChange={(event) => setDescription(event.target.value)}
                    placeholder="Décrivez le passage, ajoutez vos liens…"
                  />
                </Field>
                <Field label="Mots-clés" hint="séparés par des virgules">
                  <Input
                    value={tags}
                    onChange={(event) => setTags(event.target.value)}
                    placeholder="business, interview, motivation"
                  />
                </Field>
              </>
            ) : null}

            {platform === "tiktok" ? (
              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">Mode d'envoi</span>
                <Segmented
                  value={delivery}
                  options={[
                    { value: "direct", label: "Publication directe" },
                    { value: "draft", label: "Brouillon" },
                  ]}
                  onChange={(value) => setDelivery(value as Delivery)}
                />
                <p className="text-[10px] leading-relaxed text-dim">
                  Le brouillon arrive dans la boîte de réception de l'application TikTok :
                  tu ajoutes la couverture et tu publies depuis ton téléphone.
                </p>
              </div>
            ) : null}

            <div className="space-y-2">
              <span className="text-[13px] font-medium text-text/90">Quand publier</span>
              <Segmented
                value={mode}
                options={[
                  { value: "schedule", label: "Programmer" },
                  { value: "now", label: "Maintenant" },
                ]}
                onChange={setMode}
              />
            </div>

            {mode === "schedule" ? (
              <Field label="Date et heure" hint="heure locale">
                <Input
                  type="datetime-local"
                  value={when}
                  onChange={(event) => setWhen(event.target.value)}
                />
              </Field>
            ) : null}

            {platform === "youtube" || delivery === "direct" ? (
              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">
                  {mode === "schedule" && platform === "youtube"
                    ? "Visibilité à l'heure prévue"
                    : "Visibilité"}
                </span>
                {platform === "youtube" ? (
                  <Select
                    value={youtubePrivacy}
                    onValueChange={(value) => setYoutubePrivacy(value as YoutubePrivacy)}
                    options={YOUTUBE_PRIVACY}
                    ariaLabel="Visibilité YouTube"
                  />
                ) : (
                  <Select
                    value={tiktokPrivacy}
                    onValueChange={(value) => setTiktokPrivacy(value as TiktokPrivacy)}
                    options={TIKTOK_PRIVACY}
                    ariaLabel="Visibilité TikTok"
                  />
                )}
              </div>
            ) : null}

            <p className="text-[10px] leading-relaxed text-dim">
              {timingHint(platform, mode, delivery)}
            </p>

            <Button
              variant="primary"
              className="w-full"
              onClick={() => create.mutate()}
              disabled={create.isPending || busy}
            >
              {create.isPending ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <PlatformIcon size={14} />
              )}
              {busy
                ? "Publication en cours…"
                : platform === "youtube"
                  ? mode === "schedule"
                    ? "Programmer la publication"
                    : "Publier maintenant"
                  : mode === "schedule"
                    ? delivery === "draft"
                      ? "Programmer le brouillon"
                      : "Programmer sur TikTok"
                    : delivery === "draft"
                      ? "Déposer en brouillon"
                      : "Publier sur TikTok"}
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

          {items.length > 0 ? (
            <div className="mt-5 space-y-2 border-t border-line-soft pt-4">
              {items.map((item) => (
                <PublicationRow
                  key={item.id}
                  item={item}
                  onCancel={() => cancel.mutate(item.id)}
                  onRetry={() => retry.mutate(item.id)}
                  disabled={cancel.isPending || retry.isPending}
                />
              ))}
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

export function PublicationRow({
  item,
  onCancel,
  onRetry,
  disabled,
}: {
  item: Publication;
  onCancel: () => void;
  onRetry: () => void;
  disabled?: boolean;
}) {
  return (
    <div className="rounded-xl border border-line-soft bg-ink/40 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <StatusPill status={item.status} />
          <span className="rounded-full border border-line px-2 py-0.5 text-[9.5px] uppercase tracking-wider text-dim">
            {PLATFORM_LABEL[item.platform] ?? item.platform}
          </span>
        </div>
        <span className="mono-num text-[10px] text-dim">
          {item.publish_at
            ? formatWhen(item.publish_at)
            : item.uploaded_at
              ? formatWhen(item.uploaded_at)
              : ""}
        </span>
      </div>
      <p className="mt-2 truncate text-[12px] text-muted">{item.title}</p>
      {item.error ? (
        <p className="mt-1 text-[10.5px] leading-relaxed text-coral">{item.error}</p>
      ) : null}
      <div className="mt-2 flex flex-wrap items-center gap-3 text-[10.5px]">
        {item.video_url ? (
          <a
            href={item.video_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 text-amber hover:underline"
          >
            Voir sur {PLATFORM_LABEL[item.platform] ?? "la plateforme"}{" "}
            <ExternalLink size={10} />
          </a>
        ) : null}
        {item.status === "failed" ? (
          <button
            type="button"
            onClick={onRetry}
            disabled={disabled}
            className="inline-flex items-center gap-1 text-muted hover:text-text disabled:opacity-50"
          >
            <RotateCcw size={10} /> Relancer
          </button>
        ) : null}
        {canCancelPublication(item) ? (
          <button
            type="button"
            onClick={onCancel}
            disabled={disabled}
            className="text-dim hover:text-coral disabled:opacity-50"
          >
            Annuler
          </button>
        ) : null}
      </div>
    </div>
  );
}
