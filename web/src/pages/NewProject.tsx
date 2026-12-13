import { useMutation, useQuery } from "@tanstack/react-query";
import { FileVideo, Link2, Loader2, UploadCloud, X } from "lucide-react";
import { useRef, useState } from "react";
import { useNavigate, Link } from "react-router-dom";

import { ErrorBox, PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { Select } from "../components/ui/select";
import { Segmented } from "../components/ui/segmented";
import { api } from "../lib/api";
import { cn } from "../lib/cn";
import { fileSize } from "../lib/format";

const LANGUAGES = [
  { value: "fr", label: "Français" },
  { value: "en", label: "Anglais" },
  { value: "es", label: "Espagnol" },
  { value: "de", label: "Allemand" },
  { value: "it", label: "Italien" },
  { value: "pt", label: "Portugais" },
  { value: "nl", label: "Néerlandais" },
];

const VIDEO_EXTENSIONS = [".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".ts", ".mts"];

const STEPS = [
  ["Import", "Fichier copié, audio 16 kHz extrait, poster capturé."],
  ["Transcription", "Faster-Whisper, horodatage mot par mot, VAD activé."],
  ["Compréhension", "Blocs de ~6 min, 90 s de recouvrement, DeepSeek analyse."],
  ["Sélection", "Citations vérifiées, coupes ancrées sur les phrases, déduplication."],
  ["Montage", "9:16, sous-titres mot par mot, recadrage visage, MP4."],
] as const;

function isVideo(file: File): boolean {
  if (file.type.startsWith("video/")) return true;
  const lower = file.name.toLowerCase();
  return VIDEO_EXTENSIONS.some((extension) => lower.endsWith(extension));
}

export default function NewProject() {
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<"file" | "url">("file");
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState("fr");
  const [dragging, setDragging] = useState(false);
  const [localError, setLocalError] = useState("");

  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  const urlAllowed = settings.data?.ai.allow_url_import ?? true;
  const aiReady = settings.data?.ai.configured ?? true;

  const mutation = useMutation({
    mutationFn: (form: FormData) => api.createProject(form),
    onSuccess: ({ project }) => navigate(`/p/${project.id}`),
  });

  const accept = (candidate: File | null) => {
    setLocalError("");
    if (!candidate) return;
    if (!isVideo(candidate)) {
      setLocalError("Ce fichier n'est pas une vidéo reconnue.");
      return;
    }
    setFile(candidate);
    if (!title) setTitle(candidate.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
  };

  const submit = () => {
    setLocalError("");
    if (mode === "file" && !file) {
      setLocalError("Choisis une vidéo à importer.");
      return;
    }
    if (mode === "url" && !/^https?:\/\/.+\..+/.test(url.trim())) {
      setLocalError("Le lien doit commencer par http:// ou https://.");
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
        eyebrow="Nouveau projet"
        title="Une vidéo longue. Des passages qui tiennent debout."
        subtitle="Le traitement démarre dès l'import. L'analyse lit la transcription, pas seulement le son : les citations sont vérifiées avant d'être proposées."
      />

      {!aiReady ? (
        <div className="rounded-xl border border-amber/30 bg-amber/10 px-4 py-3 text-[12px] leading-relaxed text-amber">
          Aucune IA utilisable pour l'instant.{" "}
          <Link to="/settings" className="underline underline-offset-4">
            Ajoute une clé API dans les réglages
          </Link>{" "}
          — la transcription se fera, mais la sélection des passages échouera.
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
              { value: "file", label: "Fichier", hint: "mp4, mov, mkv" },
              { value: "url", label: "Lien", hint: "YouTube, Twitch" },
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
                        Remplacer
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setFile(null)}>
                        <X size={13} /> Retirer
                      </Button>
                    </div>
                  </>
                ) : (
                  <>
                    <span className="grid h-11 w-11 place-items-center rounded-full border border-line bg-raised text-muted">
                      <UploadCloud size={18} />
                    </span>
                    <p className="mt-4 text-sm text-text">Dépose ta vidéo ici</p>
                    <p className="mt-1 text-[11px] text-dim">
                      ou{" "}
                      <button
                        type="button"
                        className="text-amber underline-offset-4 hover:underline"
                        onClick={() => inputRef.current?.click()}
                      >
                        parcours tes fichiers
                      </button>
                    </p>
                    <p className="mt-4 max-w-xs text-[10.5px] leading-relaxed text-dim">
                      Le fichier original n'est jamais déplacé. Un lien symbolique est créé
                      dans le dossier du projet.
                    </p>
                  </>
                )}
              </div>
            ) : (
              <div className="rounded-2xl border border-line bg-ink/40 p-5">
                <div className="flex items-center gap-2 text-[11px] text-muted">
                  <Link2 size={14} className="text-amber" /> Import par lien
                </div>
                <Input
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  placeholder="https://www.youtube.com/watch?v=…"
                  className="mt-3"
                  disabled={!urlAllowed}
                />
                <p className="mt-3 text-[11px] leading-relaxed text-dim">
                  {urlAllowed
                    ? "Le téléchargement utilise yt-dlp. N'importe que du contenu dont tu as les droits, et garde la vidéo source en ligne le temps du traitement."
                    : "L'import par lien est désactivé dans la configuration."}
                </p>
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2">
              <label className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">Titre</span>
                <Input
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  placeholder="Ex. : négociation, épisode 42"
                />
              </label>
              <div className="space-y-2">
                <span className="text-[13px] font-medium text-text/90">Langue parlée</span>
                <Select
                  value={language}
                  onValueChange={setLanguage}
                  options={LANGUAGES}
                  ariaLabel="Langue parlée"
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
                {mutation.isPending ? "Envoi du fichier…" : "Lancer l'analyse"}
              </Button>
              <p className="text-[11px] text-dim">
                Le traitement est asynchrone : tu peux fermer l'onglet.
              </p>
            </div>
          </div>
        </section>

        <aside className="space-y-4">
          <div className="panel p-6">
            <p className="eyebrow">Le chemin d'un clip</p>
            <ol className="mt-5 space-y-4">
              {STEPS.map(([label, detail], index) => (
                <li key={label} className="flex gap-3">
                  <span className="mono-num mt-0.5 text-[10px] text-amber/80">
                    {String(index + 1).padStart(2, "0")}
                  </span>
                  <div>
                    <p className="text-[13px] font-medium text-text">{label}</p>
                    <p className="mt-0.5 text-[11px] leading-relaxed text-dim">{detail}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>

          <div className="rounded-[18px] border border-line-soft bg-panel/50 p-5">
            <p className="eyebrow">Ce que Pehi-Clip ne fait pas</p>
            <p className="mt-3 text-[11.5px] leading-relaxed text-dim">
              Pas de controverse fabriquée en coupant une phrase. Pas de publication
              automatique. Un passage qui a besoin de contexte est étendu, ou écarté.
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
