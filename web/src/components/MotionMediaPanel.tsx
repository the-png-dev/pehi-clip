import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  Copy,
  ExternalLink,
  Film,
  Globe,
  Image as ImageIcon,
  Link2,
  Loader2,
  Music2,
  Search,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { useRef, useState, type ChangeEvent } from "react";

import { useI18n } from "../i18n";
import { api, type MotionAsset, type ResourceResult } from "../lib/api";
import { cn } from "../lib/cn";
import { fileSize } from "../lib/format";
import { Button } from "./ui/button";
import { Input } from "./ui/input";

export function MotionMediaPanel({
  motionId,
  assets,
  busy,
  onChanged,
}: {
  motionId: string;
  assets: MotionAsset[];
  busy: boolean;
  onChanged: () => void;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);

  const settingsQuery = useQuery({
    queryKey: ["settings"],
    queryFn: api.settings,
    staleTime: 60_000,
  });
  const providers =
    settingsQuery.data?.motion.providers ?? [
      { id: "iconify", kind: "icons", configured: true },
      { id: "flaticon", kind: "icons", configured: false },
      { id: "openverse", kind: "images", configured: true },
      { id: "wikimedia", kind: "images", configured: true },
    ];

  const [panel, setPanel] = useState<"none" | "web" | "url">("none");
  const [provider, setProvider] = useState("iconify");
  const [query, setQuery] = useState("");
  const [color, setColor] = useState("#DFE1E9");
  const [results, setResults] = useState<ResourceResult[]>([]);
  const [imported, setImported] = useState<Record<string, boolean>>({});
  const [urlValue, setUrlValue] = useState("");
  const [urlName, setUrlName] = useState("");
  const [keyValue, setKeyValue] = useState("");
  const [copied, setCopied] = useState(false);
  const [localError, setLocalError] = useState("");
  const [autoInfo, setAutoInfo] = useState("");

  const providerInfo = providers.find((item) => item.id === provider);
  const flaticonReady =
    provider !== "flaticon" || Boolean(providerInfo?.configured);

  const uploadMutation = useMutation({
    mutationFn: (file: File) => api.uploadMotionAsset(motionId, file),
    onSuccess: () => {
      setLocalError("");
      onChanged();
    },
    onError: (error) => setLocalError((error as Error).message),
  });
  const deleteMutation = useMutation({
    mutationFn: (assetId: string) => api.deleteMotionAsset(motionId, assetId),
    onSuccess: () => {
      setLocalError("");
      onChanged();
    },
    onError: (error) => setLocalError((error as Error).message),
  });
  const searchMutation = useMutation({
    mutationFn: () => api.searchMotionResources(provider, query.trim(), 12),
    onSuccess: (data) => {
      setResults(data.results);
      setLocalError("");
    },
    onError: (error) => {
      setResults([]);
      setLocalError((error as Error).message);
    },
  });
  const importMutation = useMutation({
    mutationFn: (item: ResourceResult) =>
      api.importMotionResource(motionId, {
        provider: item.provider,
        id: item.id,
        color: item.kind === "icon" ? color : undefined,
        name: item.title,
      }),
    onSuccess: (_data, item) => {
      setImported((previous) => ({
        ...previous,
        [`${item.provider}:${item.id}`]: true,
      }));
      setLocalError("");
      onChanged();
    },
    onError: (error) => setLocalError((error as Error).message),
  });
  const urlMutation = useMutation({
    mutationFn: () =>
      api.importMotionAssetUrl(motionId, {
        url: urlValue.trim(),
        name: urlName.trim() || undefined,
      }),
    onSuccess: () => {
      setUrlValue("");
      setUrlName("");
      setLocalError("");
      onChanged();
    },
    onError: (error) => setLocalError((error as Error).message),
  });
  const autoMutation = useMutation({
    mutationFn: () => api.autoMotionResources(motionId),
    onSuccess: (data) => {
      setLocalError("");
      if (data.assets.length > 0) {
        setAutoInfo(t("motion.resources.autoDone", { count: data.assets.length }));
        onChanged();
      } else if (data.errors.length > 0) {
        setAutoInfo("");
        setLocalError(data.errors[0]);
      } else {
        setAutoInfo(t("motion.resources.autoEmpty"));
      }
    },
    onError: (error) => {
      setAutoInfo("");
      setLocalError((error as Error).message);
    },
  });
  const keyMutation = useMutation({
    mutationFn: (value: string) =>
      api.updateMotionProviders({ flaticon_api_key: value }),
    onSuccess: () => {
      setKeyValue("");
      setLocalError("");
      void queryClient.invalidateQueries({ queryKey: ["settings"] });
    },
    onError: (error) => setLocalError((error as Error).message),
  });

  const onFilePick = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) uploadMutation.mutate(file);
  };

  const submitSearch = () => {
    if (query.trim().length < 2 || !flaticonReady) return;
    searchMutation.mutate();
  };

  const copyCredits = async () => {
    try {
      const text = await api.motionCredits(motionId);
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch (error) {
      setLocalError((error as Error).message);
    }
  };

  const providerLabel = (id: string) => {
    const key = `motion.resources.provider.${id}`;
    const value = t(key);
    return value === key ? id : value;
  };
  const hasExternal = assets.some(
    (asset) => asset.source && asset.source !== "upload",
  );
  const errorText =
    localError ||
    (uploadMutation.error as Error | null)?.message ||
    (deleteMutation.error as Error | null)?.message ||
    (urlMutation.error as Error | null)?.message ||
    (keyMutation.error as Error | null)?.message ||
    "";

  return (
    <div className="panel space-y-3 p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="text-[11px] font-medium text-text/90">
            {t("motion.film.assetsTitle")}
          </p>
          <p className="mt-0.5 text-[10.5px] leading-relaxed text-dim">
            {t("motion.film.assetsHint")}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <input
            ref={fileRef}
            type="file"
            accept=".png,.jpg,.jpeg,.webp,.svg,.mp4,.m4v,.mov,.webm,.mp3,.m4a,.wav,.aac,.ogg,.flac,.opus,image/*,video/*,audio/*"
            className="sr-only"
            onChange={onFilePick}
          />
          <Button
            variant="secondary"
            size="sm"
            disabled={busy || uploadMutation.isPending}
            onClick={() => fileRef.current?.click()}
          >
            {uploadMutation.isPending ? (
              <Loader2 size={13} className="animate-spin" />
            ) : (
              <Upload size={13} />
            )}
            {uploadMutation.isPending
              ? t("motion.film.assetUploading")
              : t("motion.film.assetAdd")}
          </Button>
          <Button
            variant={panel === "web" ? "primary" : "secondary"}
            size="sm"
            onClick={() => {
              setPanel(panel === "web" ? "none" : "web");
              setLocalError("");
            }}
          >
            <Globe size={13} /> {t("motion.resources.searchButton")}
          </Button>
          <Button
            variant={panel === "url" ? "primary" : "secondary"}
            size="sm"
            onClick={() => {
              setPanel(panel === "url" ? "none" : "url");
              setLocalError("");
            }}
          >
            <Link2 size={13} /> {t("motion.resources.urlButton")}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={
              busy || autoMutation.isPending || uploadMutation.isPending
            }
            onClick={() => {
              setLocalError("");
              setAutoInfo("");
              autoMutation.mutate();
            }}
            title={t("motion.resources.autoHint")}
          >
            {autoMutation.isPending ? (
              <Loader2 size={13} className="animate-spin" />
            ) : (
              <Sparkles size={13} />
            )}
            {autoMutation.isPending
              ? t("motion.resources.autoRunning")
              : t("motion.resources.autoButton")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={!hasExternal}
            onClick={() => void copyCredits()}
            title={t("motion.resources.copyCredits")}
          >
            {copied ? <Check size={13} className="text-mint" /> : <Copy size={13} />}
            <span className="hidden sm:inline">
              {copied ? t("motion.resources.copied") : t("motion.resources.credits")}
            </span>
          </Button>
        </div>
      </div>

      {errorText ? (
        <p className="rounded-xl border border-coral/30 bg-coral/10 px-3 py-2 text-[11px] leading-relaxed text-coral">
          {errorText}
        </p>
      ) : null}

      {autoInfo ? (
        <p className="rounded-xl border border-mint/25 bg-mint/10 px-3 py-2 text-[11px] leading-relaxed text-mint">
          {autoInfo}
        </p>
      ) : null}

      {panel === "web" ? (
        <div className="space-y-3 rounded-xl border border-line bg-ink/40 p-3">
          <div className="flex flex-wrap gap-1">
            {providers.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={provider === item.id}
                onClick={() => {
                  setProvider(item.id);
                  setResults([]);
                  setLocalError("");
                }}
                className={cn(
                  "rounded-lg border px-2.5 py-1.5 text-[10.5px] transition-colors",
                  provider === item.id
                    ? "border-amber/50 bg-amber/10 text-text"
                    : "border-line bg-ink/40 text-dim hover:text-text",
                )}
              >
                {providerLabel(item.id)}
                {item.id === "flaticon" && !item.configured ? (
                  <span className="ml-1 text-[9px] uppercase opacity-70">
                    {t("motion.resources.keyNeeded")}
                  </span>
                ) : null}
              </button>
            ))}
          </div>

          {provider === "flaticon" && !flaticonReady ? (
            <div className="flex flex-wrap items-center gap-2">
              <Input
                type="password"
                value={keyValue}
                onChange={(event) => setKeyValue(event.target.value.slice(0, 300))}
                placeholder={t("motion.resources.flaticonKeyPlaceholder")}
                className="h-9 max-w-[260px] text-[12px]"
                autoComplete="off"
              />
              <Button
                variant="secondary"
                size="sm"
                disabled={!keyValue.trim() || keyMutation.isPending}
                onClick={() => keyMutation.mutate(keyValue.trim())}
              >
                {keyMutation.isPending ? (
                  <Loader2 size={13} className="animate-spin" />
                ) : null}
                {t("motion.resources.saveKey")}
              </Button>
              <span className="w-full text-[10px] leading-relaxed text-dim">
                {t("motion.resources.flaticonKeyHint")}
              </span>
            </div>
          ) : null}

          <div className="flex flex-wrap items-end gap-2">
            <label className="min-w-[180px] flex-1 space-y-1">
              <span className="block text-[9.5px] uppercase tracking-[0.1em] text-dim">
                {t("motion.resources.queryLabel")}
              </span>
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value.slice(0, 120))}
                onKeyDown={(event) => {
                  if (event.key === "Enter") submitSearch();
                }}
                placeholder={t("motion.resources.queryPlaceholder")}
                className="h-9 text-[12px]"
              />
            </label>
            {provider === "iconify" ? (
              <label className="space-y-1">
                <span className="block text-[9.5px] uppercase tracking-[0.1em] text-dim">
                  {t("motion.resources.colorLabel")}
                </span>
                <input
                  type="color"
                  value={color}
                  onChange={(event) => setColor(event.target.value)}
                  className="h-9 w-10 cursor-pointer rounded-lg border border-line bg-ink p-1"
                  aria-label={t("motion.resources.colorLabel")}
                />
              </label>
            ) : null}
            <Button
              variant="primary"
              size="sm"
              onClick={submitSearch}
              disabled={
                query.trim().length < 2 ||
                !flaticonReady ||
                searchMutation.isPending
              }
              className="h-9"
            >
              {searchMutation.isPending ? (
                <Loader2 size={13} className="animate-spin" />
              ) : (
                <Search size={13} />
              )}
              {t("motion.resources.search")}
            </Button>
          </div>

          {searchMutation.isSuccess && results.length === 0 ? (
            <p className="text-[10.5px] text-dim">{t("motion.resources.noResults")}</p>
          ) : null}

          {results.length > 0 ? (
            <div className="grid max-h-[420px] gap-2 overflow-y-auto pr-1 sm:grid-cols-2 xl:grid-cols-3">
              {results.map((item) => {
                const key = `${item.provider}:${item.id}`;
                const isImported = Boolean(imported[key]);
                return (
                  <div
                    key={key}
                    className="flex flex-col gap-2 rounded-xl border border-line bg-panel p-2.5"
                  >
                    <div
                      className={cn(
                        "flex h-20 items-center justify-center overflow-hidden rounded-lg",
                        item.kind === "icon"
                          ? "bg-[#E9EDF2]"
                          : "bg-ink",
                      )}
                    >
                      {item.preview_url ? (
                        <img
                          src={item.preview_url}
                          alt=""
                          loading="lazy"
                          className="max-h-16 max-w-full object-contain"
                        />
                      ) : item.kind === "icon" ? (
                        <ImageIcon size={18} className="text-dim" />
                      ) : (
                        <ImageIcon size={18} className="text-dim" />
                      )}
                    </div>
                    <div className="min-w-0">
                      <p className="truncate text-[11px] font-medium text-text">
                        {item.title}
                      </p>
                      <p className="truncate text-[9.5px] text-dim">
                        {[item.author, item.license].filter(Boolean).join(" · ")}
                      </p>
                    </div>
                    <div className="mt-auto flex items-center justify-between gap-1">
                      {item.source_url ? (
                        <a
                          href={item.source_url}
                          target="_blank"
                          rel="noreferrer"
                          className="grid h-8 w-8 place-items-center rounded-lg text-dim transition-colors hover:bg-raised hover:text-text"
                          aria-label={t("motion.resources.openSource")}
                          title={t("motion.resources.openSource")}
                        >
                          <ExternalLink size={12} />
                        </a>
                      ) : (
                        <span />
                      )}
                      <Button
                        variant={isImported ? "secondary" : "primary"}
                        size="sm"
                        disabled={isImported || importMutation.isPending || busy}
                        onClick={() => importMutation.mutate(item)}
                        className="h-8 px-2.5 text-[10.5px]"
                      >
                        {importMutation.isPending &&
                        importMutation.variables?.id === item.id ? (
                          <Loader2 size={12} className="animate-spin" />
                        ) : isImported ? (
                          <Check size={12} />
                        ) : null}
                        {isImported
                          ? t("motion.resources.imported")
                          : t("motion.resources.import")}
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      ) : null}

      {panel === "url" ? (
        <div className="space-y-2 rounded-xl border border-line bg-ink/40 p-3">
          <div className="flex flex-wrap items-end gap-2">
            <label className="min-w-[200px] flex-1 space-y-1">
              <span className="block text-[9.5px] uppercase tracking-[0.1em] text-dim">
                {t("motion.resources.urlLabel")}
              </span>
              <Input
                value={urlValue}
                onChange={(event) => setUrlValue(event.target.value.slice(0, 2000))}
                placeholder="https://…/image.png"
                className="h-9 text-[12px]"
              />
            </label>
            <label className="w-[150px] space-y-1">
              <span className="block text-[9.5px] uppercase tracking-[0.1em] text-dim">
                {t("motion.resources.nameLabel")}
              </span>
              <Input
                value={urlName}
                onChange={(event) => setUrlName(event.target.value.slice(0, 160))}
                placeholder={t("motion.resources.optional")}
                className="h-9 text-[12px]"
              />
            </label>
            <Button
              variant="primary"
              size="sm"
              disabled={urlValue.trim().length < 8 || urlMutation.isPending || busy}
              onClick={() => urlMutation.mutate()}
              className="h-9"
            >
              {urlMutation.isPending ? (
                <Loader2 size={13} className="animate-spin" />
              ) : (
                <Link2 size={13} />
              )}
              {t("motion.resources.urlImport")}
            </Button>
          </div>
          <p className="text-[10px] leading-relaxed text-dim">
            {t("motion.resources.urlHint")}
          </p>
        </div>
      ) : null}

      {assets.length === 0 ? (
        <p className="text-[11px] text-dim">{t("motion.film.assetEmpty")}</p>
      ) : (
        <ul className="grid gap-2 sm:grid-cols-2">
          {assets.map((asset) => (
            <li
              key={asset.id}
              className="flex items-center gap-2.5 rounded-xl border border-line bg-ink/40 p-2"
            >
              {asset.kind === "image" ? (
                <img
                  src={asset.url}
                  alt=""
                  className="h-10 w-10 shrink-0 rounded-lg border border-line bg-ink object-cover"
                />
              ) : (
                <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg border border-line bg-raised text-dim">
                  {asset.kind === "video" ? (
                    <Film size={15} />
                  ) : (
                    <Music2 size={15} />
                  )}
                </span>
              )}
              <span className="min-w-0 flex-1">
                <span className="mono-num block truncate text-[10.5px] text-text">
                  {asset.name}
                </span>
                <span className="mono-num block truncate text-[9.5px] uppercase tracking-[0.1em] text-dim">
                  {asset.kind}
                  {asset.width ? ` · ${asset.width}×${asset.height}` : ""}
                  {asset.duration ? ` · ${asset.duration.toFixed(1)} s` : ""}
                  {` · ${fileSize(asset.size)}`}
                </span>
                {asset.source && asset.source !== "upload" ? (
                  <span className="mt-0.5 flex flex-wrap items-center gap-x-1 gap-y-0.5 text-[9px] text-dim">
                    <span className="uppercase tracking-[0.1em] text-muted">
                      {asset.source}
                    </span>
                    {asset.author ? <span>· {asset.author}</span> : null}
                    {asset.license ? <span>· {asset.license}</span> : null}
                    {asset.source_url ? (
                      <a
                        href={asset.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-amber underline-offset-2 hover:underline"
                      >
                        {t("motion.resources.sourceLink")}
                      </a>
                    ) : null}
                  </span>
                ) : null}
              </span>
              <button
                type="button"
                onClick={() => deleteMutation.mutate(asset.id)}
                disabled={busy || deleteMutation.isPending}
                aria-label={t("motion.film.assetDelete")}
                title={t("motion.film.assetDelete")}
                className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-dim transition-colors hover:bg-coral/10 hover:text-coral disabled:opacity-25"
              >
                <Trash2 size={13} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
