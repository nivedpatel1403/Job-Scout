import { Loader2, Sparkles } from "lucide-react";
import type { RequirementEvidence } from "../api/types";
import { RequirementBadge } from "./RequirementBadge";

interface EvidenceMatrixProps {
  items: RequirementEvidence[];
  onGenerateKit?: () => void;
  generating?: boolean;
}

export function EvidenceMatrix({
  items,
  onGenerateKit,
  generating = false,
}: EvidenceMatrixProps) {
  if (items.length === 0) {
    return (
      <div className="flex flex-col gap-3 rounded-xl border border-border-muted bg-bg-base/60 p-4 text-xs text-text-muted sm:flex-row sm:items-center sm:justify-between">
        <p className="text-pretty leading-relaxed">
          No requirement evidence rows recorded for this posting yet.
        </p>
        {onGenerateKit && (
          <button
            type="button"
            disabled={generating}
            aria-busy={generating}
            onClick={onGenerateKit}
            className="btn-press inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-primary hover:border-accent-lime/45 disabled:opacity-60"
          >
            {generating ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin text-accent-lime" aria-hidden="true" />
            ) : (
              <Sparkles className="h-3.5 w-3.5 text-accent-lime" aria-hidden="true" />
            )}
            <span>{generating ? "Screening..." : "Extract & Draft Kit"}</span>
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-border-muted bg-bg-base/45">
      {/* Desktop / tablet: full 4-column table with balanced widths and zero horizontal scroll */}
      <table className="hidden w-full table-fixed border-collapse text-left text-xs sm:table">
        <colgroup>
          <col className="w-[41%]" />
          <col className="w-[104px]" />
          <col className="w-[31%]" />
          <col className="w-[20%]" />
        </colgroup>
        <thead>
          <tr className="border-b border-border-muted bg-bg-elevated/60 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
            <th className="px-3.5 py-2.5">Requirement</th>
            <th className="px-2.5 py-2.5">Status</th>
            <th className="px-3.5 py-2.5">Candidate Evidence</th>
            <th className="px-3.5 py-2.5">Quoted JD</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border-muted/65">
          {items.map((row, idx) => (
            <tr
              key={`${row.requirement}-${idx}`}
              className="align-top transition-colors hover:bg-bg-elevated/30"
            >
              <td className="px-3.5 py-3 text-pretty font-medium leading-relaxed text-text-primary [overflow-wrap:anywhere]">
                {row.requirement}
              </td>
              <td className="px-2.5 py-3">
                <RequirementBadge status={row.status} />
              </td>
              <td className="px-3.5 py-3 text-pretty leading-relaxed text-text-secondary [overflow-wrap:anywhere]">
                {row.evidence || "—"}
              </td>
              <td className="px-3.5 py-3 text-pretty italic leading-relaxed text-text-muted [overflow-wrap:anywhere]">
                {row.quoted_jd ? <>&ldquo;{row.quoted_jd}&rdquo;</> : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {/* Mobile: stacked cards so narrow viewports never clip columns */}
      <ul className="divide-y divide-border-muted/65 sm:hidden">
        {items.map((row, idx) => (
          <li key={`${row.requirement}-${idx}`} className="space-y-2 p-3.5 text-xs">
            <div className="flex items-start justify-between gap-2.5">
              <p className="min-w-0 flex-1 text-pretty font-medium leading-relaxed text-text-primary">
                {row.requirement}
              </p>
              <div className="shrink-0">
                <RequirementBadge status={row.status} />
              </div>
            </div>
            {row.evidence && (
              <p className="text-pretty leading-relaxed text-text-secondary">
                <span className="font-semibold text-text-muted">Evidence: </span>
                {row.evidence}
              </p>
            )}
            {row.quoted_jd && (
              <p className="text-pretty italic leading-relaxed text-text-muted">
                &ldquo;{row.quoted_jd}&rdquo;
              </p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
