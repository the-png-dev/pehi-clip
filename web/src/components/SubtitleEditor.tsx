import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2, RotateCcw, Save } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { useI18n } from "../i18n";
import { api, type ClipSubtitleEdit, type ClipSubtitleLine } from "../lib/api";
import { cn } from "../lib/cn";
import { clock } from "../lib/format";
import { Button } from "./ui/button";
import { Input } from "./ui/input";

function spanKey(start: number, end: number): string {
  return `${start.toFixed(3)}:${end.toFixed(3)}`;
}

function toMap(edits: ClipSubtitleEdit[]): Record<string, ClipSubtitleEdit> {
  return Object.fromEntries(edits.map((edit) => [spanKey(edit.start, edit.end), edit]));
}

function sortEdits(edits: ClipSubtitleEdit[]): ClipSubtitleEdit[] {
  return [...edits].sort((left, right) => left.start - right.start);
}

export function SubtitleEditor({
  clipId,
  disabled = false,
}: {
  clipId: string;
  disabled?: boolean;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["clip-subtitles", clipId],
    queryFn: () => api.clipSubtitles(clipId),
    refetchOnWindowFocus: false,
    staleTime: 30_000,
  });

  const [rows, setRows] = useState<ClipSubtitleLine[]>([]);
  const [edits, setEdits] = useState<Record<string, ClipSubtitleEdit>>({});
  const [baseline, setBaseline] = useState<ClipSubtitleEdit[]>([]);
  const [saved, setSaved] = useState(false);
  const dirtyRef = useRef(false);

  const apply = (lines: ClipSubtitleLine[], nextEdits: ClipSubtitleEdit[]) => {
    setRows(lines);
    setEdits(toMap(nextEdits));
    setBaseline(sortEdits(nextEdits));
  };

  useEffect(() => {
    // Un rafraîchissement de fond ne doit pas écraser une saisie en cours.
    if (!query.data || dirtyRef.current) return;
    apply(query.data.lines, query.data.edits);
    setSaved(false);
  }, [query.data]);

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["clip", clipId] });
    void queryClient.invalidateQueries({ queryKey: ["project"] });
    void queryClient.invalidateQueries({ queryKey: ["projects"] });
  };

  const save = useMutation({
    mutationFn: () => api.saveClipSubtitles(clipId, sortEdits(Object.values(edits))),
    onSuccess: (data) => {
      apply(data.lines, data.edits);
      setSaved(true);
      invalidate();
    },
  });

  const reset = useMutation({
    mutationFn: () => api.resetClipSubtitles(clipId),
    onSuccess: (data) => {
      apply(data.lines, data.edits);
      setSaved(true);
      invalidate();
    },
  });

  const current = useMemo(() => sortEdits(Object.values(edits)), [edits]);
  const dirty = JSON.stringify(current) !== JSON.stringify(baseline);
  dirtyRef.current = dirty;

  const editedCount = rows.filter((row) =>
    current.some((edit) => row.start < edit.end && row.end > edit.start),
  ).length;

  const updateRow = (index: number, value: string) => {
    const row = rows[index];
    if (!row) return;
    setSaved(false);
    setRows((previous) =>
      previous.map((item, position) => (position === index ? { ...item, text: value } : item)),
    );
    setEdits((previous) => {
      const next: Record<string, ClipSubtitleEdit> = {};
      for (const [key, edit] of Object.entries(previous)) {
        if (!(edit.start < row.end && edit.end > row.start)) next[key] = edit;
      }
      const clean = value.trim();
      if (clean && clean !== row.source_text.trim()) {
        next[spanKey(row.start, row.end)] = { start: row.start, end: row.end, text: clean };
      }
      return next;
    });
  };

  const error =
    (save.error as Error | null)?.message ??
    (reset.error as Error | null)?.message ??
    (query.error as Error | null)?.message ??
    "";

  return (
    <div className="space-y-3 rounded-xl border border-line bg-ink/40 p-3.5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[12.5px] font-medium text-text/90">{t("editor.text.title")}</p>
          <p className="mt-0.5 text-[10px] leading-relaxed text-dim">{t("editor.text.hint")}</p>
        </div>
        {editedCount > 0 ? (
          <span className="shrink-0 rounded-full border border-amber/30 bg-amber-soft px-2 py-0.5 text-[9.5px] text-amber">
            {t(editedCount === 1 ? "editor.text.editedOne" : "editor.text.editedMany", {
              count: editedCount,
            })}
          </span>
        ) : null}
      </div>

      {disabled ? (
        <p className="rounded-lg border border-line-soft bg-ink/40 px-3 py-2 text-[10.5px] text-dim">
          {t("editor.text.disabled")}
        </p>
      ) : null}

      {query.isPending ? (
        <p className="flex items-center gap-2 text-[11px] text-dim">
          <Loader2 className="animate-spin" size={12} /> {t("editor.text.loading")}
        </p>
      ) : rows.length === 0 ? (
        <p className="text-[11px] text-dim">{t("editor.text.empty")}</p>
      ) : (
        <div className="max-h-64 space-y-1.5 overflow-y-auto pr-1">
          {rows.map((row, index) => {
            const edited = current.some(
              (edit) => row.start < edit.end && row.end > edit.start,
            );
            return (
              <div
                key={`${spanKey(row.start, row.end)}-${index}`}
                className="grid grid-cols-[46px_minmax(0,1fr)] items-center gap-2"
              >
                <span className="mono-num text-[10px] text-dim">{clock(row.start)}</span>
                <Input
                  value={row.text}
                  onChange={(event) => updateRow(index, event.target.value)}
                  onFocus={() => setSaved(false)}
                  aria-label={t("editor.text.lineAria", { time: clock(row.start) })}
                  placeholder={t("editor.text.placeholder")}
                  maxLength={500}
                  disabled={disabled || save.isPending}
                  className={cn(
                    "h-9 text-[12px]",
                    edited && "border-amber/40 bg-amber-soft/40",
                  )}
                />
              </div>
            );
          })}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button
          size="sm"
          variant="ghost"
          className="whitespace-nowrap"
          onClick={() => reset.mutate()}
          disabled={disabled || reset.isPending || current.length === 0}
        >
          {reset.isPending ? (
            <Loader2 className="animate-spin" size={12} />
          ) : (
            <RotateCcw size={12} />
          )}
          {t("editor.text.reset")}
        </Button>
        <Button
          size="sm"
          variant="primary"
          className="ml-auto whitespace-nowrap"
          onClick={() => save.mutate()}
          disabled={disabled || save.isPending || !dirty || rows.length === 0}
        >
          {save.isPending ? <Loader2 className="animate-spin" size={12} /> : <Save size={12} />}
          {t("editor.text.save")}
        </Button>
      </div>

      <div aria-live="polite" className="min-h-4">
        {saved && !dirty ? (
          <p className="flex items-center gap-1.5 text-[10px] text-mint">
            <Check size={11} /> {t("editor.text.saved")}
          </p>
        ) : null}
        {error ? <p className="text-[10px] text-coral">{error}</p> : null}
      </div>
    </div>
  );
}
