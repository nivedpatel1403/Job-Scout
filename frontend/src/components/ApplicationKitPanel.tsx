import { useEffect, useState } from "react";
import { Copy, Check, Sparkles, RefreshCw, Loader2 } from "lucide-react";
import type { ApplicationKit } from "../api/types";
import { useToast } from "./ToastContext";

interface ApplicationKitPanelProps {
  draft: ApplicationKit;
  onUpdateCoverNote?: (nextNote: string) => void;
  onGenerateKit?: () => void;
  generating?: boolean;
}

export function ApplicationKitPanel({
  draft,
  onUpdateCoverNote,
  onGenerateKit,
  generating = false,
}: ApplicationKitPanelProps) {
  const { pushToast } = useToast();
  const [coverNote, setCoverNote] = useState(draft.cover_note);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const hasDraft = Boolean(
    draft.fit_summary.trim() ||
      draft.tailored_bullets.length > 0 ||
      draft.cover_note.trim() ||
      draft.questions_to_ask.length > 0
  );

  useEffect(() => {
    setCoverNote(draft.cover_note);
  }, [draft.cover_note]);

  async function copyText(key: string, text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      pushToast(`${label} copied to clipboard`);
      window.setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      pushToast("Clipboard unavailable — select text to copy manually", "info");
    }
  }

  return (
    <div className="space-y-4">
      {!hasDraft ? (
        <div className="flex flex-col gap-3 rounded-xl border border-border-muted bg-bg-base/55 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <h3 className="text-sm font-semibold text-text-heading">
              No Application Kit Drafted Yet
            </h3>
            <p className="mt-1 text-pretty text-xs leading-relaxed text-text-muted">
              Generate a tailored fit summary, resume bullets, cover note, and interview questions from your profile for this role.
            </p>
          </div>
          {onGenerateKit && (
            <button
              type="button"
              disabled={generating}
              aria-busy={generating}
              onClick={onGenerateKit}
              className="btn-press btn-lime inline-flex shrink-0 items-center gap-1.5 rounded-xl bg-accent-lime px-3.5 py-2 text-xs font-semibold text-[#0b120d] hover:bg-accent-lime-hover disabled:opacity-60"
            >
              {generating ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              <span>{generating ? "Generating Kit..." : "Generate Application Kit"}</span>
            </button>
          )}
        </div>
      ) : (
        <div className="rounded-xl border border-border-muted bg-bg-base/55 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-text-heading">Fit Summary</h3>
            {onGenerateKit && (
              <button
                type="button"
                disabled={generating}
                aria-busy={generating}
                onClick={onGenerateKit}
                className="btn-press inline-flex items-center gap-1.5 rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1 text-[11px] font-medium text-text-secondary hover:text-text-primary disabled:opacity-60"
              >
                {generating ? (
                  <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                ) : (
                  <RefreshCw className="h-3 w-3" aria-hidden="true" />
                )}
                <span>{generating ? "Generating..." : "Regenerate Kit"}</span>
              </button>
            )}
          </div>
          <p className="mt-1.5 text-pretty text-sm leading-relaxed text-text-secondary">
            {draft.fit_summary || "Fit summary unavailable."}
          </p>
        </div>
      )}

      {draft.tailored_bullets.length > 0 && (
        <div className="rounded-xl border border-border-muted bg-bg-base/55 p-4">
          <h3 className="text-sm font-semibold text-text-heading">
            Tailored Resume Bullets
          </h3>
          <ul className="mt-3 space-y-2.5">
            {draft.tailored_bullets.map((bullet, idx) => {
              const key = `bullet-${idx}`;
              return (
                <li
                  key={key}
                  className="flex items-start justify-between gap-3 rounded-lg border border-border-muted/70 bg-bg-card/80 px-3 py-2.5 text-xs leading-relaxed text-text-secondary"
                >
                  <span>• {bullet}</span>
                  <button
                    type="button"
                    onClick={() => copyText(key, bullet, "Resume bullet")}
                    aria-label={`Copy bullet ${idx + 1}`}
                    className="btn-press inline-flex shrink-0 items-center gap-1 rounded-md border border-border-muted bg-bg-elevated px-2 py-1 text-[11px] font-medium text-text-secondary hover:text-text-primary"
                  >
                    {copiedKey === key ? (
                      <Check className="h-3 w-3 text-accent-lime" aria-hidden="true" />
                    ) : (
                      <Copy className="h-3 w-3" aria-hidden="true" />
                    )}
                    <span>{copiedKey === key ? "Copied" : "Copy"}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      <div className="rounded-xl border border-border-muted bg-bg-base/55 p-4">
        <div className="flex items-center justify-between gap-3">
          <label
            htmlFor="kit-cover-note"
            className="text-sm font-semibold text-text-heading"
          >
            Cover Note
          </label>
          <button
            type="button"
            onClick={() => copyText("cover", coverNote, "Cover note")}
            className="btn-press inline-flex items-center gap-1.5 rounded-lg border border-border-muted bg-bg-elevated px-3 py-1 text-xs font-medium text-text-secondary hover:text-text-primary"
          >
            {copiedKey === "cover" ? (
              <Check className="h-3.5 w-3.5 text-accent-lime" aria-hidden="true" />
            ) : (
              <Copy className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            <span>{copiedKey === "cover" ? "Copied" : "Copy Note"}</span>
          </button>
        </div>
        <textarea
          id="kit-cover-note"
          rows={5}
          value={coverNote}
          onChange={(e) => {
            setCoverNote(e.target.value);
            onUpdateCoverNote?.(e.target.value);
          }}
          className="mt-2.5 w-full rounded-xl border border-border-muted bg-bg-card p-3 text-sm leading-relaxed text-text-primary placeholder:text-text-muted focus:border-accent-lime"
          placeholder="Draft or edit your tailored cover note..."
        />
      </div>

      {draft.questions_to_ask.length > 0 && (
        <div className="rounded-xl border border-border-muted bg-bg-base/55 p-4">
          <h3 className="text-sm font-semibold text-text-heading">
            Questions to Ask
          </h3>
          <ol className="mt-2.5 list-decimal space-y-1.5 pl-5 text-xs leading-relaxed text-text-secondary">
            {draft.questions_to_ask.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ol>
        </div>
      )}

      {draft.gaps.length > 0 && (
        <div className="rounded-xl border border-status-amber/35 bg-status-amber/10 p-4">
          <h3 className="text-sm font-semibold text-amber-200">
            Gaps &amp; Review Notes
          </h3>
          <ul className="mt-2 space-y-1 text-xs leading-relaxed text-amber-100/90">
            {draft.gaps.map((g) => (
              <li key={g}>• {g}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
