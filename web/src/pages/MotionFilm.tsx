import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Clapperboard,
  Copy,
  Download,
  Eye,
  Loader2,
  Music2,
  Plus,
  Save,
  Sparkles,
  Trash2,
  Wand2,
  X,
} from "lucide-react";
import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type InputHTMLAttributes,
} from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { MotionMediaPanel } from "../components/MotionMediaPanel";
import { ErrorBox, PageHeader } from "../components/PageHeader";
import { StatusPill } from "../components/StatusPill";
import { Button, buttonVariants } from "../components/ui/button";
import { Dialog } from "../components/ui/dialog";
import { Field, Input, Textarea } from "../components/ui/input";
import { Progress, Skeleton } from "../components/ui/progress";
import { Select } from "../components/ui/select";
import { useI18n } from "../i18n";
import {
  api,
  type AudioCue,
  type BrandContext,
  type MotionAsset,
  type MotionScene,
  type MotionScript,
  type MotionTemplateId,
  type MotionTemplateInfo,
  type MotionTransitionId,
} from "../lib/api";
import { cn } from "../lib/cn";
import { duration as formatDuration, relativeDate } from "../lib/format";

interface DraftState {
  script: MotionScript | null;
  title: string;
  baseTitle: string;
  baseScript: string;
  stamp: string;
}

const FALLBACK_FIELDS: Record<MotionTemplateId, string[]> = {
  kinetic_title: ["kicker", "text", "subtext"],
  brand: ["kicker", "text", "subtext"],
  exchange: ["kicker", "text", "subtext"],
  roll: ["text", "lines"],
  stat: ["kicker", "text", "subtext"],
  passing_words: ["kicker", "text", "lines"],
  end_card: ["kicker", "text", "subtext"],
  custom: ["code"],
};

const CUSTOM_STARTER = `import skia as sk

def render_frame(t, i, ctx):
    surface = sk.Surface(ctx.width, ctx.height)
    surface.getCanvas().clear(0xFF080B10)
    return surface.makeImageSnapshot().toarray()[..., :3]
`;

const EMPTY_BRAND: BrandContext = {
  name: "",
  baseline: "",
  positioning: "",
  audience: "",
  tone: "",
  proof_points: [],
  offers: [],
  cta: "",
  legal: "",
  website: "",
  links: [],
};

function normalizeBrand(value?: Partial<BrandContext> | null): BrandContext {
  return {
    ...EMPTY_BRAND,
    ...(value ?? {}),
    proof_points: value?.proof_points ?? [],
    offers: value?.offers ?? [],
    links: value?.links ?? [],
  };
}

const FALLBACK_TRANSITIONS: MotionTransitionId[] = [
  "cut",
  "resolution_cut",
  "bands",
  "seam",
  "matte",
  "rack",
];

function cloneScript(script: MotionScript): MotionScript {
  return JSON.parse(JSON.stringify(script)) as MotionScript;
}

function newSceneId(): string {
  return `s${Math.random().toString(36).slice(2, 8)}`;
}

function clampDuration(value: number, fallback: number): number {
  if (!Number.isFinite(value)) return fallback;
  return Math.round(Math.max(0.5, Math.min(12, value)) * 100) / 100;
}

function CommaListInput({
  value,
  onChange,
  ...props
}: Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> & {
  value: string[];
  onChange: (value: string[]) => void;
}) {
  const [text, setText] = useState(value.join(", "));
  useEffect(() => {
    const parsed = text
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    if (parsed.join("\u0000") !== value.join("\u0000")) {
      setText(value.join(", "));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  return (
    <Input
      {...props}
      value={text}
      onChange={(event) => {
        const raw = event.target.value;
        setText(raw);
        onChange(
          raw
            .split(",")
            .map((item) => item.trim())
            .filter(Boolean)
            .slice(0, 6),
        );
      }}
    />
  );
}

export default function MotionFilm() {
  const { motionId = "" } = useParams();
  const { t } = useI18n();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const audioRef = useRef<HTMLInputElement>(null);
  const logoRef = useRef<HTMLInputElement>(null);

  const settingsQuery = useQuery({
    queryKey: ["settings"],
    queryFn: api.settings,
    staleTime: 60_000,
  });
  const query = useQuery({
    queryKey: ["motion-film", motionId],
    queryFn: () => api.motionFilm(motionId),
    refetchInterval: (q) => {
      const film = q.state.data?.film;
      const job = q.state.data?.job;
      const busy =
        film?.status === "planning" ||
        film?.status === "rendering" ||
        job?.status === "queued" ||
        job?.status === "running";
      return busy ? 1200 : false;
    },
  });

  const film = query.data?.film;
  const settings = settingsQuery.data;
  const motion = settings?.motion;

  const [draftState, setDraftState] = useState<DraftState | null>(null);
  const [planOpen, setPlanOpen] = useState(false);
  const [instruction, setInstruction] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [previewState, setPreviewState] = useState<
    Record<string, { url?: string; error?: string; loading?: boolean }>
  >({});
  const [tab, setTab] = useState<"edit" | "context">("edit");
  const [ctxDraft, setCtxDraft] = useState<{
    brief: string;
    context: string;
    brand: BrandContext;
    baseJson: string;
    stamp: string;
  } | null>(null);
  const [kitId, setKitId] = useState("");
  const [kitName, setKitName] = useState("");

  const serverScript = film?.script ?? null;
  const serverJson = JSON.stringify(serverScript);

  useEffect(() => {
    if (!film) return;
    const stamp = `${film.updated_at}|${film.status}|${film.rendered_at}`;
    setDraftState((previous) => {
      if (!previous) {
        return {
          script: serverScript ? cloneScript(serverScript) : null,
          title: film.title,
          baseTitle: film.title,
          baseScript: serverJson,
          stamp,
        };
      }
      if (previous.stamp === stamp) return previous;
      const dirty =
        JSON.stringify(previous.script) !== previous.baseScript ||
        previous.title !== previous.baseTitle;
      if (dirty) return { ...previous, stamp };
      return {
        script: serverScript ? cloneScript(serverScript) : null,
        title: film.title,
        baseTitle: film.title,
        baseScript: serverJson,
        stamp,
      };
    });
  }, [film, serverScript, serverJson]);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["motion-film", motionId] });
    void queryClient.invalidateQueries({ queryKey: ["motion-films"] });
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!draftState?.script) throw new Error(t("motion.film.noScript"));
      const nextTitle = draftState.title.trim();
      const updated = await api.patchMotion(motionId, {
        title: nextTitle,
        script: draftState.script,
      });
      return updated;
    },
    onSuccess: () => {
      setDraftState((previous) =>
        previous
          ? {
              ...previous,
              title: previous.title.trim(),
              baseTitle: previous.title.trim(),
              baseScript: JSON.stringify(previous.script),
            }
          : previous,
      );
      invalidate();
    },
  });

  const renderMutation = useMutation({
    mutationFn: async (payload: { dirty: boolean }) => {
      if (payload.dirty && draftState?.script) {
        const nextTitle = draftState.title.trim();
        await api.patchMotion(motionId, {
          title: nextTitle,
          script: draftState.script,
        });
        setDraftState((previous) =>
          previous
            ? {
                ...previous,
                title: nextTitle,
                baseTitle: nextTitle,
                baseScript: JSON.stringify(previous.script),
              }
            : previous,
        );
      }
      return api.renderMotion(motionId);
    },
    onSuccess: invalidate,
  });

  const planMutation = useMutation({
    mutationFn: (text: string) => api.planMotion(motionId, text.trim()),
    onSuccess: () => {
      setPlanOpen(false);
      setInstruction("");
      setDraftState((previous) =>
        previous
          ? { ...previous, script: null, baseScript: "null", stamp: "__planning__" }
          : previous,
      );
      invalidate();
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => api.deleteMotion(motionId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["motion-films"] });
      navigate("/motion");
    },
  });

  const brandKitsQuery = useQuery({
    queryKey: ["brand-kits"],
    queryFn: api.brandKits,
  });
  const serverCtxJson = JSON.stringify({
    brief: film?.brief ?? "",
    context: film?.context ?? "",
    brand: normalizeBrand(film?.brand),
  });
  useEffect(() => {
    if (!film) return;
    const stamp = `${film.updated_at}|${film.status}`;
    setCtxDraft((previous) => {
      const server = JSON.parse(serverCtxJson) as {
        brief: string;
        context: string;
        brand: BrandContext;
      };
      if (!previous) {
        return { ...server, baseJson: serverCtxJson, stamp };
      }
      if (previous.stamp === stamp) return previous;
      const dirty =
        JSON.stringify({
          brief: previous.brief,
          context: previous.context,
          brand: previous.brand,
        }) !== previous.baseJson;
      if (dirty) return { ...previous, stamp };
      return { ...server, baseJson: serverCtxJson, stamp };
    });
  }, [film, serverCtxJson]);

  const contextMutation = useMutation({
    mutationFn: async () => {
      if (!ctxDraft) return "";
      const nextTitle = (draftState?.title ?? film?.title ?? "").trim();
      await api.patchMotion(motionId, {
        title: nextTitle,
        brief: ctxDraft.brief,
        context: ctxDraft.context,
        brand: ctxDraft.brand,
      });
      return nextTitle;
    },
    onSuccess: (nextTitle) => {
      setDraftState((previous) =>
        previous
          ? { ...previous, title: nextTitle, baseTitle: nextTitle }
          : previous,
      );
      setCtxDraft((previous) =>
        previous
          ? {
              ...previous,
              baseJson: JSON.stringify({
                brief: previous.brief,
                context: previous.context,
                brand: previous.brand,
              }),
            }
          : previous,
      );
      invalidate();
    },
  });
  const applyKitMutation = useMutation({
    mutationFn: (id: string) => api.applyBrandKit(motionId, id),
    onSuccess: () => {
      invalidate();
      setDraftState(null);
      setCtxDraft(null);
    },
  });
  const saveKitMutation = useMutation({
    mutationFn: async () => {
      if (!ctxDraft) throw new Error(t("motion.kits.noContext"));
      const response = await api.createBrandKit({
        name: kitName.trim(),
        brand: ctxDraft.brand,
        palette: script?.palette,
        font: script?.font,
        logo_from_motion_id: motionId,
      });
      return response.kit;
    },
    onSuccess: (kit) => {
      setKitName("");
      setKitId(kit.id);
      void queryClient.invalidateQueries({ queryKey: ["brand-kits"] });
    },
  });
  const deleteKitMutation = useMutation({
    mutationFn: (id: string) => api.deleteBrandKit(id),
    onSuccess: (_data, id) => {
      if (kitId === id) setKitId("");
      void queryClient.invalidateQueries({ queryKey: ["brand-kits"] });
    },
  });

  const audioMutation = useMutation({
    mutationFn: (action: { file?: File }) =>
      action.file
        ? api.uploadMotionAudio(motionId, action.file)
        : api.deleteMotionAudio(motionId),
    onSuccess: invalidate,
  });

  const logoMutation = useMutation({
    mutationFn: (action: { file?: File }) =>
      action.file
        ? api.uploadMotionLogo(motionId, action.file)
        : api.deleteMotionLogo(motionId),
    onSuccess: invalidate,
  });


  if (query.isPending || settingsQuery.isPending) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-10 w-56" />
        <div className="grid gap-5 lg:grid-cols-[1.3fr_1fr]">
          <Skeleton className="h-[520px] w-full" />
          <Skeleton className="h-[420px] w-full" />
        </div>
      </div>
    );
  }

  if (query.isError || !film) {
    return (
      <ErrorBox
        message={(query.error as Error | null)?.message ?? t("motion.film.noScript")}
      />
    );
  }

  const script = draftState?.script ?? null;
  const assets: MotionAsset[] = query.data?.assets ?? [];
  const audioAssets = assets.filter((asset) => asset.kind === "audio");
  const titleValue = draftState?.title ?? film.title;
  const dirty =
    draftState !== null &&
    (JSON.stringify(draftState.script) !== draftState.baseScript ||
      draftState.title !== draftState.baseTitle);
  const planning = film.status === "planning";
  const rendering = film.status === "rendering";
  const busy = planning || rendering;
  const ready = film.status === "ready" && Boolean(film.output_url);
  const total = script
    ? Math.round(script.scenes.reduce((sum, scene) => sum + scene.duration, 0) * 100) / 100
    : 0;
  const minTotal = motion?.defaults.min_duration_s ?? 4;
  const maxTotal = motion?.defaults.max_duration_s ?? 60;
  const rangeError = Boolean(script) && (total < minTotal - 0.01 || total > maxTotal + 0.01);
  const actionError =
    (saveMutation.error as Error | null)?.message ||
    (renderMutation.error as Error | null)?.message ||
    (planMutation.error as Error | null)?.message ||
    (deleteMutation.error as Error | null)?.message ||
    (audioMutation.error as Error | null)?.message ||
    (logoMutation.error as Error | null)?.message ||
    (contextMutation.error as Error | null)?.message ||
    (applyKitMutation.error as Error | null)?.message ||
    (saveKitMutation.error as Error | null)?.message ||
    (deleteKitMutation.error as Error | null)?.message ||
    "";

  const updateScript = (updater: (current: MotionScript) => MotionScript) => {
    setDraftState((previous) =>
      previous?.script ? { ...previous, script: updater(previous.script) } : previous,
    );
  };

  const updateScene = (index: number, patch: Partial<MotionScene>) => {
    updateScript((current) => ({
      ...current,
      scenes: current.scenes.map((scene, position) =>
        position === index ? { ...scene, ...patch } : scene,
      ),
    }));
  };

  const normalizeScenes = (scenes: MotionScene[]): MotionScene[] =>
    scenes.map((scene, position) =>
      position === 0
        ? { ...scene, transition: { type: "cut", duration: 0 } }
        : scene,
    );

  const moveScene = (index: number, direction: -1 | 1) => {
    updateScript((current) => {
      const target = index + direction;
      if (target < 0 || target >= current.scenes.length) return current;
      const scenes = [...current.scenes];
      [scenes[index], scenes[target]] = [scenes[target], scenes[index]];
      return { ...current, scenes: normalizeScenes(scenes) };
    });
  };

  const deleteScene = (index: number) => {
    updateScript((current) => {
      if (current.scenes.length <= 1) return current;
      return {
        ...current,
        scenes: normalizeScenes(
          current.scenes.filter((_, position) => position !== index),
        ),
      };
    });
  };

  const duplicateScene = (index: number) => {
    updateScript((current) => {
      if (current.scenes.length >= 12) return current;
      const original = current.scenes[index];
      const copy: MotionScene = {
        ...JSON.parse(JSON.stringify(original)),
        id: newSceneId(),
      };
      const scenes = [...current.scenes];
      scenes.splice(index + 1, 0, copy);
      return { ...current, scenes: normalizeScenes(scenes) };
    });
  };

  const addScene = () => {
    updateScript((current) => {
      if (current.scenes.length >= 12) return current;
      const scene: MotionScene = {
        id: newSceneId(),
        template: "kinetic_title",
        duration: 2.5,
        kicker: "",
        text: t("motion.film.sampleText"),
        subtext: "",
        lines: [],
        emphasis: [],
        ground: "auto",
        transition: { type: "seam", duration: 0.4 },
      };
      return { ...current, scenes: [...current.scenes, scene] };
    });
  };

  const changeTemplate = (index: number, template: MotionTemplateId) => {
    updateScript((current) => {
      const sample = t("motion.film.sampleText");
      const scenes = current.scenes.map((scene, position) => {
        if (position !== index) return scene;
        const text = scene.text || sample;
        const next: MotionScene = { ...scene, template };
        if (template === "custom") {
          if (!(scene.code || "").trim()) next.code = CUSTOM_STARTER;
        } else if (template === "brand") {
          next.text = text;
          next.ground = scene.ground || "auto";
        } else if (template === "exchange") {
          next.text = text;
          next.subtext =
            scene.subtext || scene.lines[0] || `${sample} ?`;
        } else if (template === "stat") {
          next.text = scene.text || "×2";
          next.subtext = scene.subtext || scene.lines[0] || sample;
        } else if (template === "roll") {
          if (!scene.lines.length) {
            next.lines = [text, scene.subtext || `${sample} 2`];
            next.text = "";
          }
        } else if (template === "passing_words") {
          next.text = text;
        } else if (!next.text) {
          next.text = sample;
        }
        return next;
      });
      return { ...current, scenes };
    });
  };

  const changePalette = (paletteId: string) => {
    const palette = motion?.palettes.find((item) => item.id === paletteId);
    if (!palette) return;
    updateScript((current) => ({
      ...current,
      palette: {
        id: palette.id,
        ground: palette.ground,
        ink: palette.ink,
        accent: palette.accent,
      },
    }));
  };

  const setPaletteColor = (channel: "ground" | "ink" | "accent", value: string) => {
    updateScript((current) => ({
      ...current,
      palette: { ...current.palette, [channel]: value.toUpperCase() },
    }));
  };

  const templateInfo = (template: MotionTemplateId): MotionTemplateInfo | undefined =>
    motion?.templates.find((item) => item.id === template);
  const templateLabel = (template: MotionTemplateId, info?: MotionTemplateInfo) => {
    const key = `motion.template.${template}.label`;
    const value = t(key);
    return value === key ? info?.label ?? template : value;
  };
  const templateDescription = (template: MotionTemplateId, info?: MotionTemplateInfo) => {
    const key = `motion.template.${template}.description`;
    const value = t(key);
    return value === key ? info?.description ?? "" : value;
  };
  const templateOptions = (
    motion?.templates.map((item) => ({
      value: item.id,
      label: templateLabel(item.id, item),
    })) ?? (Object.keys(FALLBACK_FIELDS) as MotionTemplateId[]).map((id) => ({
      value: id,
      label: templateLabel(id),
    }))
  );
  const transitionOptions = (motion?.transitions.map((item) => item.id) ?? FALLBACK_TRANSITIONS).map(
    (id) => {
      const key = `motion.transition.${id}.label`;
      const value = t(key);
      const info = motion?.transitions.find((item) => item.id === id);
      return { value: id, label: value === key ? info?.label ?? id : value };
    },
  );
  const groundOptions = (motion?.grounds ?? ["auto", "solid", "grid", "glow"]).map(
    (id) => {
      const key = `motion.ground.${id}.label`;
      const value = t(key);
      return { value: id, label: value === key ? id : value };
    },
  );
  const paletteLabel = (id: string, fallback: string) => {
    const key = `motion.palette.${id}.label`;
    const value = t(key);
    return value === key ? fallback : value;
  };
  const textLabel = (template: MotionTemplateId) =>
    template === "stat"
      ? t("motion.film.textLabelStat")
      : template === "end_card"
        ? t("motion.film.textLabelEnd")
        : template === "brand"
          ? t("motion.film.textLabelBrand")
          : t("motion.film.textLabel");
  const subtextLabel = (template: MotionTemplateId) =>
    template === "exchange"
      ? t("motion.film.subtextLabelExchange")
      : template === "stat"
        ? t("motion.film.subtextLabelStat")
        : template === "end_card" || template === "brand"
          ? t("motion.film.subtextLabelEnd")
          : t("motion.film.subtextLabel");
  const fontOptions = (
    motion?.fonts ?? [
      { id: "inter" as const, label: "Inter" },
      { id: "geist" as const, label: "Geist + JetBrains Mono" },
    ]
  ).map((item) => {
    const key = `motion.font.${item.id}.label`;
    const value = t(key);
    return { value: item.id, label: value === key ? item.label : value };
  });

  const onAudioPick = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) audioMutation.mutate({ file });
  };
  const onLogoPick = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) logoMutation.mutate({ file });
  };
  const previewScene = async (index: number, sceneId: string) => {
    setPreviewState((previous) => ({
      ...previous,
      [sceneId]: { loading: true },
    }));
    try {
      if (dirty && draftState?.script) {
        const nextTitle = draftState.title.trim();
        await api.patchMotion(motionId, {
          title: nextTitle,
          script: draftState.script,
        });
        setDraftState((previous) =>
          previous
            ? {
                ...previous,
                title: nextTitle,
                baseTitle: nextTitle,
                baseScript: JSON.stringify(previous.script),
              }
            : previous,
        );
        void queryClient.invalidateQueries({ queryKey: ["motion-film", motionId] });
      }
      const response = await fetch(api.motionPreviewUrl(motionId, index));
      if (!response.ok) {
        let detail = t("motion.film.previewError");
        try {
          const payload = await response.json();
          if (typeof payload?.detail === "string") detail = payload.detail;
        } catch {
          /* non-JSON error */
        }
        throw new Error(detail);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      setPreviewState((previous) => {
        const old = previous[sceneId]?.url;
        if (old) URL.revokeObjectURL(old);
        return { ...previous, [sceneId]: { url } };
      });
    } catch (error) {
      setPreviewState((previous) => ({
        ...previous,
        [sceneId]: { error: (error as Error).message || t("motion.film.previewError") },
      }));
    }
  };
  const updateCue = (index: number, patch: Partial<AudioCue>) => {
    updateScript((current) => ({
      ...current,
      audio: (current.audio || []).map((cue, position) =>
        position === index ? { ...cue, ...patch } : cue,
      ),
    }));
  };
  const addCue = () => {
    if (!audioAssets.length) return;
    updateScript((current) => ({
      ...current,
      audio: [
        ...(current.audio || []),
        { asset: audioAssets[0].id, at: 0, gain_db: 0, loop: false },
      ],
    }));
  };
  const deleteCue = (index: number) => {
    updateScript((current) => ({
      ...current,
      audio: (current.audio || []).filter((_, position) => position !== index),
    }));
  };

  const contextDirty =
    ctxDraft !== null &&
    JSON.stringify({
      brief: ctxDraft.brief,
      context: ctxDraft.context,
      brand: ctxDraft.brand,
    }) !== ctxDraft.baseJson;
  const titleDirty = Boolean(
    draftState && draftState.title.trim() !== draftState.baseTitle.trim(),
  );
  const updateBrand = (patch: Partial<BrandContext>) => {
    setCtxDraft((previous) =>
      previous
        ? { ...previous, brand: { ...previous.brand, ...patch } }
        : previous,
    );
  };
  const updateBrandList = (
    key: "proof_points" | "offers" | "links",
    value: string,
  ) => {
    updateBrand({
      [key]: value
        .split("\n")
        .map((item) => item.trim())
        .filter(Boolean),
    } as Partial<BrandContext>);
  };
  const brandKits = brandKitsQuery.data?.kits ?? [];
  const selectedKit = brandKits.find((kit) => kit.id === kitId);

  const canSave =
    Boolean(script) &&
    dirty &&
    !busy &&
    !rangeError &&
    Boolean(titleValue.trim()) &&
    !saveMutation.isPending;
  const canRender =
    Boolean(script) &&
    !busy &&
    !rangeError &&
    !renderMutation.isPending &&
    !saveMutation.isPending;

  const renderPanel = script ? (
    <aside className="order-1 lg:order-2">
      <div className="panel overflow-hidden lg:sticky lg:top-6">
        <div className="flex items-center justify-between gap-3 border-b border-line-soft px-4 py-3">
          <p className="eyebrow">{t("motion.film.previewTitle")}</p>
          <StatusPill status={film.status} />
        </div>
        <div className="relative flex min-h-[240px] items-center justify-center bg-ink p-3">
          {ready ? (
            <video
              key={`${film.output_url}-${film.rendered_at}`}
              src={film.output_url}
              poster={film.poster_url || undefined}
              controls
              playsInline
              className="max-h-[58vh] w-auto max-w-full rounded-lg ring-1 ring-white/10"
            />
          ) : (
            <div className="flex w-full flex-col items-center justify-center gap-3 px-6 py-10 text-center">
              {rendering ? (
                <>
                  <Loader2 size={22} className="animate-spin text-amber" />
                  <p className="text-[12px] text-text">
                    {film.stage || t("motion.film.rendering")}
                  </p>
                  <div className="w-52">
                    <Progress value={film.progress || 0.05} />
                  </div>
                </>
              ) : (
                <>
                  <span className="grid h-12 w-12 place-items-center rounded-full border border-line bg-raised text-dim">
                    <Clapperboard size={19} />
                  </span>
                  <p className="max-w-xs text-[11.5px] leading-relaxed text-dim">
                    {t("motion.film.noPreview")}
                  </p>
                </>
              )}
            </div>
          )}
        </div>
        <div className="space-y-3 border-t border-line-soft p-4">
          {ready ? (
            <a
              href={film.output_url}
              download
              className={cn(buttonVariants({ variant: "secondary", size: "sm" }), "w-full")}
            >
              <Download size={13} /> {t("motion.film.download")}
            </a>
          ) : null}
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              size="sm"
              onClick={() => renderMutation.mutate({ dirty })}
              disabled={!canRender}
            >
              {renderMutation.isPending || rendering ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <Sparkles size={14} />
              )}
              {renderMutation.isPending || rendering
                ? t("motion.film.rendering")
                : film.rendered_at
                  ? t("motion.film.renderAgain")
                  : t("motion.film.render")}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => saveMutation.mutate()}
              disabled={!canSave}
            >
              {saveMutation.isPending ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <Save size={14} />
              )}
              {saveMutation.isPending ? t("motion.film.saving") : t("motion.film.save")}
            </Button>
            {dirty ? (
              <span className="text-[10.5px] text-amber">{t("motion.film.unsaved")}</span>
            ) : null}
          </div>
          {rangeError ? (
            <p className="text-[10.5px] text-coral">
              {t("motion.film.durationRange", { min: minTotal, max: maxTotal })}
            </p>
          ) : null}
          {dirty && film.status === "ready" ? (
            <p className="text-[10.5px] text-amber">{t("motion.film.scriptEdited")}</p>
          ) : null}
          {!dirty && film.rendered_at && !busy ? (
            <p className="mono-num text-[10px] text-dim">
              {t("motion.film.savedAt", { date: relativeDate(film.rendered_at) })}
            </p>
          ) : null}
          <div className="border-t border-line-soft pt-3.5">
            <p className="eyebrow">{t("motion.film.audioLabel")}</p>
            <input
              ref={audioRef}
              type="file"
              accept="audio/*,.mp3,.m4a,.wav,.aac,.ogg,.flac,.opus"
              className="sr-only"
              onChange={onAudioPick}
            />
            {film.has_audio ? (
              <div className="mt-2.5 space-y-2">
                <audio
                  controls
                  preload="metadata"
                  src={film.audio_url}
                  className="h-9 w-full"
                />
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={audioMutation.isPending || rendering}
                    onClick={() => audioRef.current?.click()}
                  >
                    {audioMutation.isPending && audioMutation.variables?.file ? (
                      <Loader2 size={13} className="animate-spin" />
                    ) : (
                      <Music2 size={13} />
                    )}
                    {t("motion.film.audioReplace")}
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={audioMutation.isPending || rendering}
                    onClick={() => audioMutation.mutate({})}
                  >
                    {audioMutation.isPending && !audioMutation.variables?.file ? (
                      <Loader2 size={13} className="animate-spin" />
                    ) : (
                      <X size={13} />
                    )}
                    {t("motion.film.audioRemove")}
                  </Button>
                </div>
              </div>
            ) : (
              <div className="mt-2.5">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={audioMutation.isPending || rendering}
                  onClick={() => audioRef.current?.click()}
                >
                  {audioMutation.isPending ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Music2 size={13} />
                  )}
                  {audioMutation.isPending
                    ? t("motion.film.audioUploading")
                    : t("motion.film.audioAdd")}
                </Button>
              </div>
            )}
            <p className="mt-2 text-[10px] leading-relaxed text-dim">
              {t("motion.film.audioNote", {
                duration: formatDuration(script ? total : film.duration_s),
              })}{" "}
              {t("motion.new.audioHint", { max: motion?.max_audio_mb ?? 25 })}
            </p>
            <div className="mt-4 border-t border-line-soft pt-3.5">
              <div className="flex items-center justify-between gap-2">
                <p className="eyebrow">{t("motion.film.cuesTitle")}</p>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={addCue}
                  disabled={!audioAssets.length || busy}
                >
                  <Plus size={12} /> {t("motion.film.cueAdd")}
                </Button>
              </div>
              <p className="mt-1.5 text-[10px] leading-relaxed text-dim">
                {audioAssets.length ? t("motion.film.cuesHint") : t("motion.film.cueNoAssets")}
              </p>
              {(script.audio || []).length > 0 ? (
                <div className="mt-2.5 space-y-2">
                  {(script.audio || []).map((cue, cueIndex) => (
                    <div
                      key={cueIndex}
                      className="space-y-2 rounded-xl border border-line bg-ink/40 p-2.5"
                    >
                      <div className="flex items-center gap-2">
                        <Select
                          value={audioAssets.some((a) => a.id === cue.asset) ? cue.asset : ""}
                          onValueChange={(value) => updateCue(cueIndex, { asset: value })}
                          options={audioAssets.map((asset) => ({
                            value: asset.id,
                            label: asset.name,
                          }))}
                          ariaLabel={t("motion.film.cueAsset")}
                          className="h-8 flex-1 text-[11px]"
                        />
                        <button
                          type="button"
                          onClick={() => deleteCue(cueIndex)}
                          disabled={busy}
                          aria-label={t("motion.film.cueDelete")}
                          title={t("motion.film.cueDelete")}
                          className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-dim transition-colors hover:bg-coral/10 hover:text-coral disabled:opacity-25"
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                      <div className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
                        <label className="space-y-1">
                          <span className="block text-[9px] uppercase tracking-[0.1em] text-dim">
                            {t("motion.film.cueAt")}
                          </span>
                          <input
                            type="number"
                            min={0}
                            step={0.1}
                            value={cue.at}
                            onChange={(event) =>
                              updateCue(cueIndex, {
                                at: Math.max(0, Number(event.target.value) || 0),
                              })
                            }
                            className="mono-num h-8 w-full rounded-lg border border-line bg-ink/60 px-2 text-right text-[11px] text-text focus:border-amber/60 focus:outline-none"
                          />
                        </label>
                        <label className="space-y-1">
                          <span className="block text-[9px] uppercase tracking-[0.1em] text-dim">
                            {t("motion.film.cueGain")}
                          </span>
                          <input
                            type="number"
                            min={-40}
                            max={12}
                            step={0.5}
                            value={cue.gain_db}
                            onChange={(event) =>
                              updateCue(cueIndex, {
                                gain_db: Math.max(
                                  -40,
                                  Math.min(12, Number(event.target.value) || 0),
                                ),
                              })
                            }
                            className="mono-num h-8 w-full rounded-lg border border-line bg-ink/60 px-2 text-right text-[11px] text-text focus:border-amber/60 focus:outline-none"
                          />
                        </label>
                        <label className="flex h-8 items-center gap-1.5 text-[10px] text-muted">
                          <input
                            type="checkbox"
                            checked={cue.loop}
                            onChange={(event) =>
                              updateCue(cueIndex, { loop: event.target.checked })
                            }
                            className="h-3.5 w-3.5 accent-amber"
                          />
                          {t("motion.film.cueLoop")}
                        </label>
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </aside>
  ) : null;

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/motion"
          className="mb-5 inline-flex items-center gap-1.5 text-[11px] text-dim transition-colors hover:text-muted"
        >
          <ArrowLeft size={12} /> {t("motion.film.back")}
        </Link>
        <PageHeader
          eyebrow={t("motion.eyebrow")}
          title={titleValue.trim() || t("motion.film.untitled")}
          subtitle={
            <span className="mono-num flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-dim">
              <span>{film.format}</span>
              <span>·</span>
              <span>{film.fps} fps</span>
              <span>·</span>
              <span>{formatDuration(script ? total : film.duration_s)}</span>
              <span>·</span>
              <StatusPill status={film.status} />
            </span>
          }
          actions={
            <>
              {ready ? (
                <a
                  href={film.output_url}
                  download
                  className={buttonVariants({ variant: "secondary", size: "sm" })}
                >
                  <Download size={13} /> {t("motion.film.download")}
                </a>
              ) : null}
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setPlanOpen(true)}
                disabled={busy || planMutation.isPending}
              >
                <Wand2 size={13} /> {t("motion.film.regenerate")}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setDeleteOpen(true)}
                disabled={busy}
                aria-label={t("motion.film.delete")}
                title={t("motion.film.delete")}
              >
                <Trash2 size={13} />
              </Button>
            </>
          }
        />
      </div>

      {actionError ? <ErrorBox message={actionError} /> : null}
      {film.status === "failed" && film.error && film.error !== actionError ? (
        <ErrorBox message={film.error} />
      ) : null}

      {planning ? (
        <div className="grid gap-5 lg:grid-cols-[1.2fr_0.8fr]">
          <div className="panel flex flex-col items-center justify-center gap-4 px-6 py-20 text-center">
            <span className="relative grid h-14 w-14 place-items-center rounded-full border border-amber/30 bg-amber/10 text-amber">
              <Loader2 size={22} className="animate-spin" />
            </span>
            <div>
              <h2 className="font-display text-[26px] leading-tight">
                {t("motion.film.planningTitle")}
              </h2>
              <p className="mx-auto mt-2 max-w-sm text-[12px] leading-relaxed text-dim">
                {t("motion.film.planningBody")}
              </p>
            </div>
            <div className="w-56">
              <Progress value={film.progress || 0.08} />
            </div>
            {film.stage ? (
              <p className="mono-num text-[10.5px] text-muted">{film.stage}</p>
            ) : null}
          </div>
          <div className="panel hidden p-5 lg:block">
            <p className="eyebrow">{t("motion.film.briefLabel")}</p>
            <p className="mt-3 text-[12.5px] leading-relaxed text-muted">{film.brief}</p>
          </div>
        </div>
      ) : film.status === "failed" && !script ? (
        <div className="panel flex flex-col items-center gap-4 px-6 py-16 text-center">
          <span className="grid h-12 w-12 place-items-center rounded-full border border-coral/30 bg-coral/10 text-coral">
            <X size={19} />
          </span>
          <div>
            <h2 className="font-display text-[26px] leading-tight">
              {t("motion.film.failedTitle")}
            </h2>
            {film.error ? (
              <p className="mx-auto mt-2 max-w-xl text-[12px] leading-relaxed text-coral">
                {film.error}
              </p>
            ) : null}
          </div>
          <Button
            variant="primary"
            size="sm"
            onClick={() => planMutation.mutate("")}
            disabled={planMutation.isPending}
          >
            {planMutation.isPending ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <Sparkles size={14} />
            )}
            {t("motion.film.retryPlan")}
          </Button>
        </div>
      ) : script && draftState ? (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.15fr)_minmax(340px,0.85fr)] lg:items-start">
          <section className="order-2 space-y-4 lg:order-1">
            <div className="flex flex-wrap items-center gap-1 rounded-xl border border-line bg-ink/60 p-1">
              {(["edit", "context"] as const).map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => setTab(item)}
                  aria-pressed={tab === item}
                  className={cn(
                    "rounded-lg px-3.5 py-2 text-[11.5px] font-medium transition-colors",
                    tab === item
                      ? "bg-raised text-text shadow-[inset_0_0_0_1px_rgba(247,181,65,0.25)]"
                      : "text-dim hover:text-muted",
                  )}
                >
                  {t(`motion.tab.${item}`)}
                </button>
              ))}
            </div>
            {tab === "context" ? (
              <>
            <div className="panel space-y-4 p-5">
              <Field label={t("motion.film.titleLabel")}>
                <Input
                  value={titleValue}
                  onChange={(event) =>
                    setDraftState((previous) =>
                      previous
                        ? { ...previous, title: event.target.value.slice(0, 120) }
                        : previous,
                    )
                  }
                  maxLength={120}
                />
              </Field>
              <Field label={t("motion.film.briefLabel")}>
                <Textarea
                  value={ctxDraft?.brief ?? ""}
                  onChange={(event) =>
                    setCtxDraft((previous) =>
                      previous
                        ? { ...previous, brief: event.target.value.slice(0, 4000) }
                        : previous,
                    )
                  }
                  maxLength={4000}
                  className="min-h-24 text-[12px] leading-relaxed"
                />
              </Field>
              <Field
                label={t("motion.film.contextLabel")}
                hint={t("motion.film.contextHint")}
              >
                <Textarea
                  value={ctxDraft?.context ?? ""}
                  onChange={(event) =>
                    setCtxDraft((previous) =>
                      previous
                        ? { ...previous, context: event.target.value.slice(0, 12000) }
                        : previous,
                    )
                  }
                  maxLength={12000}
                  className="min-h-24 text-[12px] leading-relaxed"
                />
              </Field>
              <div className="space-y-2.5">
                <p className="text-[11px] font-medium text-text/90">
                  {t("motion.film.paletteLabel")}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {(motion?.palettes ?? []).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      title={paletteLabel(item.id, item.label)}
                      aria-label={paletteLabel(item.id, item.label)}
                      aria-pressed={script.palette.id === item.id}
                      onClick={() => changePalette(item.id)}
                      className={cn(
                        "flex items-center gap-1 rounded-full border px-1.5 py-1 transition-all",
                        script.palette.id === item.id
                          ? "border-amber/60 bg-amber/10"
                          : "border-line hover:border-dim",
                      )}
                    >
                      <span
                        className="h-4 w-4 rounded-full border border-white/15"
                        style={{ background: item.ground }}
                      />
                      <span
                        className="h-4 w-4 rounded-full border border-white/15"
                        style={{ background: item.ink }}
                      />
                      <span
                        className="h-4 w-4 rounded-full border border-white/15"
                        style={{ background: item.accent }}
                      />
                    </button>
                  ))}
                </div>
                <div className="grid grid-cols-3 gap-2">
                  {(
                    [
                      ["ground", t("motion.film.groundColor")],
                      ["ink", t("motion.film.inkColor")],
                      ["accent", t("motion.film.accentColor")],
                    ] as const
                  ).map(([channel, label]) => (
                    <label
                      key={channel}
                      className="flex items-center gap-2 rounded-lg border border-line bg-ink/40 px-2 py-1.5"
                    >
                      <input
                        type="color"
                        value={script.palette[channel]}
                        onChange={(event) => setPaletteColor(channel, event.target.value)}
                        className="h-6 w-6 shrink-0 cursor-pointer rounded border-0 bg-transparent p-0"
                        aria-label={label}
                      />
                      <span className="min-w-0">
                        <span className="block truncate text-[9.5px] uppercase tracking-[0.1em] text-dim">
                          {label}
                        </span>
                        <span className="mono-num block text-[9.5px] text-muted">
                          {script.palette[channel]}
                        </span>
                      </span>
                    </label>
                  ))}
                </div>
              </div>
              <div className="grid gap-4 border-t border-line-soft pt-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <span className="block text-[11px] font-medium text-text/90">
                    {t("motion.film.typographyLabel")}
                  </span>
                  <Select
                    value={script.font}
                    onValueChange={(value) =>
                      updateScript((current) => ({
                        ...current,
                        font: value as MotionScript["font"],
                      }))
                    }
                    options={fontOptions}
                    ariaLabel={t("motion.film.typographyLabel")}
                    className="h-10 text-[12px]"
                  />
                </div>
                <div className="space-y-2">
                  <span className="block text-[11px] font-medium text-text/90">
                    {t("motion.film.logoLabel")}
                  </span>
                  <input
                    ref={logoRef}
                    type="file"
                    accept=".svg,.png,image/svg+xml,image/png"
                    className="sr-only"
                    onChange={onLogoPick}
                  />
                  <div className="flex flex-wrap items-center gap-2">
                    {film.has_logo ? (
                      <img
                        src={film.logo_url}
                        alt=""
                        className="h-10 w-10 rounded-lg border border-line bg-ink object-contain p-1"
                      />
                    ) : null}
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={busy || logoMutation.isPending}
                      onClick={() => logoRef.current?.click()}
                    >
                      {logoMutation.isPending && logoMutation.variables?.file ? (
                        <Loader2 size={13} className="animate-spin" />
                      ) : null}
                      {film.has_logo
                        ? t("motion.film.logoReplace")
                        : t("motion.film.logoAdd")}
                    </Button>
                    {film.has_logo ? (
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={busy || logoMutation.isPending}
                        onClick={() => logoMutation.mutate({})}
                        aria-label={t("motion.film.logoRemove")}
                      >
                        {logoMutation.isPending && !logoMutation.variables?.file ? (
                          <Loader2 size={13} className="animate-spin" />
                        ) : (
                          <X size={13} />
                        )}
                      </Button>
                    ) : null}
                    <span className="w-full text-[10px] leading-relaxed text-dim">
                      {t("motion.film.logoHint")}
                    </span>
                  </div>
                </div>
              </div>
            </div>

            <div className="panel space-y-4 p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="eyebrow">{t("motion.brand.title")}</p>
                  <p className="mt-1 text-[10.5px] leading-relaxed text-dim">
                    {t("motion.brand.hint")}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {contextDirty || titleDirty ? (
                    <span className="text-[10.5px] text-amber">
                      {t("motion.context.unsaved")}
                    </span>
                  ) : null}
                  <Button
                    variant="primary"
                    size="sm"
                    disabled={
                      (!contextDirty && !titleDirty) || contextMutation.isPending
                    }
                    onClick={() => contextMutation.mutate()}
                  >
                    {contextMutation.isPending ? (
                      <Loader2 size={13} className="animate-spin" />
                    ) : (
                      <Save size={13} />
                    )}
                    {contextMutation.isPending
                      ? t("motion.context.saving")
                      : t("motion.context.save")}
                  </Button>
                </div>
              </div>
              <p className="text-[10px] leading-relaxed text-dim">
                {t("motion.context.regenerateHint")}
              </p>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label={t("motion.brand.name")}>
                  <Input
                    value={ctxDraft?.brand.name ?? ""}
                    onChange={(event) =>
                      updateBrand({ name: event.target.value.slice(0, 120) })
                    }
                    maxLength={120}
                  />
                </Field>
                <Field label={t("motion.brand.baseline")}>
                  <Input
                    value={ctxDraft?.brand.baseline ?? ""}
                    onChange={(event) =>
                      updateBrand({ baseline: event.target.value.slice(0, 200) })
                    }
                    maxLength={200}
                  />
                </Field>
                <Field label={t("motion.brand.positioning")} className="sm:col-span-2">
                  <Textarea
                    value={ctxDraft?.brand.positioning ?? ""}
                    onChange={(event) =>
                      updateBrand({ positioning: event.target.value.slice(0, 800) })
                    }
                    className="min-h-20 text-[12px] leading-relaxed"
                  />
                </Field>
                <Field label={t("motion.brand.audience")}>
                  <Input
                    value={ctxDraft?.brand.audience ?? ""}
                    onChange={(event) =>
                      updateBrand({ audience: event.target.value.slice(0, 800) })
                    }
                  />
                </Field>
                <Field label={t("motion.brand.tone")}>
                  <Input
                    value={ctxDraft?.brand.tone ?? ""}
                    onChange={(event) =>
                      updateBrand({ tone: event.target.value.slice(0, 800) })
                    }
                  />
                </Field>
                <Field label={t("motion.brand.cta")}>
                  <Input
                    value={ctxDraft?.brand.cta ?? ""}
                    onChange={(event) =>
                      updateBrand({ cta: event.target.value.slice(0, 120) })
                    }
                    maxLength={120}
                  />
                </Field>
                <Field label={t("motion.brand.website")}>
                  <Input
                    value={ctxDraft?.brand.website ?? ""}
                    onChange={(event) =>
                      updateBrand({ website: event.target.value.slice(0, 200) })
                    }
                    maxLength={200}
                  />
                </Field>
                <Field label={t("motion.brand.legal")} className="sm:col-span-2">
                  <Textarea
                    value={ctxDraft?.brand.legal ?? ""}
                    onChange={(event) =>
                      updateBrand({ legal: event.target.value.slice(0, 800) })
                    }
                    className="min-h-20 text-[12px] leading-relaxed"
                  />
                </Field>
                <Field
                  label={t("motion.brand.proofs")}
                  hint={t("motion.brand.listHint")}
                >
                  <Textarea
                    value={(ctxDraft?.brand.proof_points ?? []).join("\n")}
                    onChange={(event) =>
                      updateBrandList("proof_points", event.target.value)
                    }
                    className="min-h-24 text-[12px] leading-relaxed"
                  />
                </Field>
                <Field
                  label={t("motion.brand.offers")}
                  hint={t("motion.brand.listHint")}
                >
                  <Textarea
                    value={(ctxDraft?.brand.offers ?? []).join("\n")}
                    onChange={(event) =>
                      updateBrandList("offers", event.target.value)
                    }
                    className="min-h-24 text-[12px] leading-relaxed"
                  />
                </Field>
                <Field
                  label={t("motion.brand.links")}
                  hint={t("motion.brand.listHint")}
                  className="sm:col-span-2"
                >
                  <Textarea
                    value={(ctxDraft?.brand.links ?? []).join("\n")}
                    onChange={(event) => updateBrandList("links", event.target.value)}
                    className="min-h-20 text-[12px] leading-relaxed"
                  />
                </Field>
              </div>
            </div>

            <div className="panel space-y-3 p-5">
              <div>
                <p className="eyebrow">{t("motion.kits.title")}</p>
                <p className="mt-1 text-[10.5px] leading-relaxed text-dim">
                  {t("motion.kits.hint")}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Select
                  value={kitId}
                  onValueChange={setKitId}
                  options={[
                    { value: "", label: t("motion.kits.none") },
                    ...brandKits.map((kit) => ({ value: kit.id, label: kit.name })),
                  ]}
                  ariaLabel={t("motion.kits.title")}
                  className="h-10 min-w-[180px] flex-1 text-[12px]"
                />
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={!kitId || applyKitMutation.isPending || busy}
                  onClick={() => applyKitMutation.mutate(kitId)}
                >
                  {applyKitMutation.isPending ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Wand2 size={13} />
                  )}
                  {t("motion.kits.apply")}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={!kitId || deleteKitMutation.isPending}
                  onClick={() => deleteKitMutation.mutate(kitId)}
                  aria-label={t("motion.kits.delete")}
                  title={t("motion.kits.delete")}
                >
                  {deleteKitMutation.isPending ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Trash2 size={13} />
                  )}
                </Button>
              </div>
              <div className="flex flex-wrap items-center gap-2 border-t border-line-soft pt-3">
                <Input
                  value={kitName}
                  onChange={(event) => setKitName(event.target.value.slice(0, 80))}
                  placeholder={t("motion.kits.namePlaceholder")}
                  className="h-9 max-w-[240px] text-[12px]"
                  maxLength={80}
                />
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={
                    !kitName.trim() || !ctxDraft || saveKitMutation.isPending || busy
                  }
                  onClick={() => saveKitMutation.mutate()}
                >
                  {saveKitMutation.isPending ? (
                    <Loader2 size={13} className="animate-spin" />
                  ) : (
                    <Save size={13} />
                  )}
                  {t("motion.kits.save")}
                </Button>
                {selectedKit?.logo_url ? (
                  <img
                    src={selectedKit.logo_url}
                    alt=""
                    className="h-8 w-8 rounded-lg border border-line bg-ink object-contain p-0.5"
                  />
                ) : null}
                {selectedKit ? (
                  <span className="text-[10px] text-dim">
                    {[selectedKit.font, selectedKit.palette?.accent]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                ) : null}
              </div>
            </div>
              </>
            ) : (
              <>
                <MotionMediaPanel
                  motionId={motionId}
                  assets={assets}
                  busy={busy}
                  onChanged={invalidate}
                />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="font-display text-[25px] leading-none">
                  {t("motion.film.scenesTitle")}
                </h2>
                <p className="mt-1.5 text-[10.5px] text-dim">
                  {t("motion.film.scenesHint")}
                </p>
              </div>
              <div className="flex items-center gap-3">
                <span
                  className={cn(
                    "mono-num text-[11px]",
                    rangeError ? "text-coral" : "text-muted",
                  )}
                >
                  {t("motion.film.totalDuration", { duration: formatDuration(total) })}
                </span>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={addScene}
                  disabled={script.scenes.length >= 12 || busy}
                >
                  <Plus size={13} /> {t("motion.film.addScene")}
                </Button>
              </div>
            </div>

            {rangeError ? (
              <ErrorBox
                message={t("motion.film.durationRange", { min: minTotal, max: maxTotal })}
              />
            ) : null}

            <div className="space-y-3">
              {script.scenes.map((scene, index) => {
                const info = templateInfo(scene.template);
                const fields = info?.fields ?? FALLBACK_FIELDS[scene.template];
                return (
                  <article key={scene.id} className="panel overflow-hidden">
                    <div className="flex flex-wrap items-center gap-2 border-b border-line-soft bg-raised/40 px-3 py-2.5">
                      <span className="mono-num grid h-6 min-w-6 place-items-center rounded-md border border-line px-1 text-[9.5px] text-amber">
                        {String(index + 1).padStart(2, "0")}
                      </span>
                      <div className="min-w-[140px] flex-1">
                        <Select
                          value={scene.template}
                          onValueChange={(value) =>
                            changeTemplate(index, value as MotionTemplateId)
                          }
                          options={templateOptions}
                          ariaLabel={t("motion.film.templateLabel")}
                          className="h-9 text-[12px]"
                        />
                      </div>
                      <label className="flex items-center gap-1.5 text-[10px] text-dim">
                        <span className="sr-only">{t("motion.film.durationLabel")}</span>
                        <input
                          type="number"
                          min={0.5}
                          max={12}
                          step={0.1}
                          value={scene.duration}
                          disabled={busy}
                          onChange={(event) =>
                            updateScene(index, {
                              duration: clampDuration(Number(event.target.value), scene.duration),
                            })
                          }
                          className="mono-num h-9 w-[66px] rounded-lg border border-line bg-ink/60 px-2 text-right text-[12px] text-text transition-colors focus:border-amber/60 focus:outline-none focus:ring-1 focus:ring-amber/25"
                        />
                        s
                      </label>
                      <div className="flex items-center gap-0.5">
                        <button
                          type="button"
                          onClick={() => previewScene(index, scene.id)}
                          disabled={busy || Boolean(previewState[scene.id]?.loading)}
                          aria-label={t("motion.film.previewScene")}
                          title={t("motion.film.previewScene")}
                          className="grid h-8 w-8 place-items-center rounded-lg text-dim transition-colors hover:bg-raised hover:text-text disabled:opacity-25 disabled:hover:bg-transparent"
                        >
                          {previewState[scene.id]?.loading ? (
                            <Loader2 size={13} className="animate-spin" />
                          ) : (
                            <Eye size={13} />
                          )}
                        </button>
                        <button
                          type="button"
                          onClick={() => moveScene(index, -1)}
                          disabled={index === 0 || busy}
                          aria-label={t("motion.film.moveUp")}
                          title={t("motion.film.moveUp")}
                          className="grid h-8 w-8 place-items-center rounded-lg text-dim transition-colors hover:bg-raised hover:text-text disabled:opacity-25 disabled:hover:bg-transparent"
                        >
                          <ArrowUp size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => moveScene(index, 1)}
                          disabled={index === script.scenes.length - 1 || busy}
                          aria-label={t("motion.film.moveDown")}
                          title={t("motion.film.moveDown")}
                          className="grid h-8 w-8 place-items-center rounded-lg text-dim transition-colors hover:bg-raised hover:text-text disabled:opacity-25 disabled:hover:bg-transparent"
                        >
                          <ArrowDown size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => duplicateScene(index)}
                          disabled={script.scenes.length >= 12 || busy}
                          aria-label={t("motion.film.duplicateScene")}
                          title={t("motion.film.duplicateScene")}
                          className="grid h-8 w-8 place-items-center rounded-lg text-dim transition-colors hover:bg-raised hover:text-text disabled:opacity-25 disabled:hover:bg-transparent"
                        >
                          <Copy size={13} />
                        </button>
                        <button
                          type="button"
                          onClick={() => deleteScene(index)}
                          disabled={script.scenes.length <= 1 || busy}
                          aria-label={t("motion.film.deleteScene")}
                          title={t("motion.film.deleteScene")}
                          className="grid h-8 w-8 place-items-center rounded-lg text-dim transition-colors hover:bg-coral/10 hover:text-coral disabled:opacity-25 disabled:hover:bg-transparent"
                        >
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                    <div className="space-y-3 p-3.5">
                      {templateDescription(scene.template, info) ? (
                        <p className="text-[10.5px] leading-relaxed text-dim">
                          {templateDescription(scene.template, info)}
                        </p>
                      ) : null}
                      {previewState[scene.id]?.error ? (
                        <p className="text-[10.5px] leading-relaxed text-coral">
                          {previewState[scene.id]?.error}
                        </p>
                      ) : null}
                      {previewState[scene.id]?.url ? (
                        <img
                          src={previewState[scene.id]?.url}
                          alt=""
                          className="max-h-64 w-auto max-w-full rounded-lg border border-line bg-ink object-contain"
                        />
                      ) : null}
                      {scene.template === "custom" ? (
                        <Field
                          label={t("motion.film.codeLabel")}
                          hint={t("motion.film.codeHint")}
                          className="sm:col-span-2"
                        >
                          <Textarea
                            value={scene.code || ""}
                            onChange={(event) =>
                              updateScene(index, { code: event.target.value })
                            }
                            spellCheck={false}
                            className="min-h-[240px] font-mono text-[11px] leading-relaxed"
                          />
                        </Field>
                      ) : (
                      <div className="grid gap-3 sm:grid-cols-2">
                        {fields.includes("kicker") ? (
                          <Field
                            label={t("motion.film.kickerLabel")}
                            className="sm:col-span-2"
                          >
                            <Input
                              value={scene.kicker}
                              onChange={(event) =>
                                updateScene(index, { kicker: event.target.value.slice(0, 40) })
                              }
                              maxLength={40}
                            />
                          </Field>
                        ) : null}
                        {fields.includes("text") ? (
                          <Field label={textLabel(scene.template)} className="sm:col-span-2">
                            <Input
                              value={scene.text}
                              onChange={(event) =>
                                updateScene(index, { text: event.target.value.slice(0, 120) })
                              }
                              maxLength={120}
                            />
                          </Field>
                        ) : null}
                        {fields.includes("subtext") ? (
                          <Field
                            label={subtextLabel(scene.template)}
                            className="sm:col-span-2"
                          >
                            <Input
                              value={scene.subtext}
                              onChange={(event) =>
                                updateScene(index, {
                                  subtext: event.target.value.slice(0, 160),
                                })
                              }
                              maxLength={160}
                            />
                          </Field>
                        ) : null}
                        {fields.includes("lines") ? (
                          <Field
                            label={t("motion.film.linesLabel")}
                            hint={
                              scene.template === "passing_words"
                                ? t("motion.film.linesHintPassing")
                                : t("motion.film.linesHint")
                            }
                            className="sm:col-span-2"
                          >
                            <Textarea
                              value={scene.lines.join("\n")}
                              onChange={(event) =>
                                updateScene(index, {
                                  lines: event.target.value.split("\n").slice(0, 6),
                                })
                              }
                              className="min-h-[76px] text-[12px] leading-relaxed"
                            />
                          </Field>
                        ) : null}
                      </div>
                      )}
                      <div
                        className={cn(
                          "grid gap-3",
                          scene.template === "custom" ? "sm:grid-cols-1" : "sm:grid-cols-2",
                        )}
                      >
                        {scene.template !== "custom" ? (
                          <Field
                            label={t("motion.film.emphasisLabel")}
                            hint={t("motion.film.emphasisHint")}
                          >
                            <CommaListInput
                              value={scene.emphasis}
                              onChange={(value) => updateScene(index, { emphasis: value })}
                              placeholder="mot, expression"
                            />
                          </Field>
                        ) : null}
                        <div
                          className={cn(
                            "grid gap-2",
                            scene.template === "custom" ? "grid-cols-1" : "grid-cols-2",
                          )}
                        >
                          {scene.template !== "custom" ? (
                            <div className="space-y-2">
                              <span className="block text-[13px] font-medium text-text/90">
                                {t("motion.film.groundLabel")}
                              </span>
                              <Select
                                value={scene.ground}
                                onValueChange={(value) =>
                                  updateScene(index, { ground: value as MotionScene["ground"] })
                                }
                                options={groundOptions}
                                ariaLabel={t("motion.film.groundLabel")}
                                className="h-10 text-[12px]"
                              />
                            </div>
                          ) : null}
                          <div className="space-y-2">
                            <span className="block text-[13px] font-medium text-text/90">
                              {t("motion.film.transitionLabel")}
                            </span>
                            {index === 0 ? (
                              <p className="flex h-10 items-center text-[10.5px] leading-tight text-dim">
                                {t("motion.film.firstTransition")}
                              </p>
                            ) : (
                              <Select
                                value={scene.transition.type}
                                onValueChange={(value) =>
                                  updateScene(index, {
                                    transition: {
                                      ...scene.transition,
                                      type: value as MotionTransitionId,
                                      duration:
                                        value === "cut"
                                          ? 0
                                          : scene.transition.duration || 0.4,
                                    },
                                  })
                                }
                                options={transitionOptions}
                                ariaLabel={t("motion.film.transitionLabel")}
                                className="h-10 text-[12px]"
                              />
                            )}
                          </div>
                        </div>
                      </div>
                      {index > 0 && scene.transition.type !== "cut" ? (
                        <label className="flex items-center gap-2 text-[10.5px] text-dim">
                          {t("motion.film.transitionDuration")}
                          <input
                            type="number"
                            min={0.1}
                            max={0.9}
                            step={0.05}
                            value={scene.transition.duration}
                            onChange={(event) =>
                              updateScene(index, {
                                transition: {
                                  ...scene.transition,
                                  duration: Math.max(
                                    0.05,
                                    Math.min(0.9, Number(event.target.value) || 0.1),
                                  ),
                                },
                              })
                            }
                            className="mono-num h-8 w-[64px] rounded-lg border border-line bg-ink/60 px-2 text-right text-[11px] text-text focus:border-amber/60 focus:outline-none"
                          />
                          s
                        </label>
                      ) : null}
                    </div>
                  </article>
                );
              })}
            </div>
              </>
            )}
          </section>
          {renderPanel}
        </div>
      ) : (
        <div className="panel flex flex-col items-center gap-4 px-6 py-16 text-center">
          <p className="text-[12px] text-dim">{t("motion.film.noScript")}</p>
          <Button
            variant="primary"
            size="sm"
            onClick={() => planMutation.mutate("")}
            disabled={planMutation.isPending}
          >
            <Sparkles size={14} /> {t("motion.film.retryPlan")}
          </Button>
        </div>
      )}

      <Dialog
        open={planOpen}
        onOpenChange={setPlanOpen}
        title={t("motion.film.regenerateTitle")}
        description={t("motion.film.regenerateBody")}
      >
        <div className="space-y-4">
          <Field label={t("motion.film.instructionLabel")}>
            <Textarea
              value={instruction}
              onChange={(event) => setInstruction(event.target.value.slice(0, 600))}
              placeholder={t("motion.film.instructionPlaceholder")}
              maxLength={600}
              className="min-h-24 text-[12.5px]"
            />
          </Field>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="ghost" size="sm" onClick={() => setPlanOpen(false)}>
              {t("common.cancel")}
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => planMutation.mutate(instruction)}
              disabled={planMutation.isPending}
            >
              {planMutation.isPending ? (
                <Loader2 size={14} className="animate-spin" />
              ) : (
                <Wand2 size={14} />
              )}
              {t("motion.film.regenerateSubmit")}
            </Button>
          </div>
        </div>
      </Dialog>

      <Dialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={t("motion.film.deleteTitle")}
        description={t("motion.film.deleteBody")}
      >
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={() => setDeleteOpen(false)}>
            {t("common.cancel")}
          </Button>
          <Button
            variant="danger"
            size="sm"
            onClick={() => deleteMutation.mutate()}
            disabled={deleteMutation.isPending}
          >
            {deleteMutation.isPending ? (
              <Loader2 size={14} className="animate-spin" />
            ) : (
              <Trash2 size={14} />
            )}
            {t("motion.film.deleteConfirm")}
          </Button>
        </div>
      </Dialog>
    </div>
  );
}
