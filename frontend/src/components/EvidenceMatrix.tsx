import type { RequirementEvidence } from "../api/types";
import { RequirementBadge } from "./RequirementBadge";

interface EvidenceMatrixProps {
  items: RequirementEvidence[];
}

export function EvidenceMatrix({ items }: EvidenceMatrixProps) {
  if (items.length === 0) {
    return (
      <div className="rounded-xl border border-border-muted bg-bg-base/60 p-5 text-sm text-text-muted">
        No requirement evidence rows recorded for this posting yet. Run screening to extract JD requirements.
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-border-muted bg-bg-base/50">
      <table className="w-full min-w-[600px] border-collapse text-left text-xs">
        <thead>
          <tr className="border-b border-border-muted bg-bg-elevated/60 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
            <th className="px-4 py-3">Requirement</th>
            <th className="px-3 py-3">Status</th>
            <th className="px-4 py-3">Candidate Evidence</th>
            <th className="px-4 py-3">Quoted JD</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border-muted/70">
          {items.map((row) => (
            <tr key={row.requirement} className="align-top hover:bg-bg-elevated/30">
              <td className="px-4 py-3 font-medium text-text-primary">
                {row.requirement}
              </td>
              <td className="px-3 py-3">
                <RequirementBadge status={row.status} />
              </td>
              <td className="px-4 py-3 leading-relaxed text-text-secondary">
                {row.evidence}
              </td>
              <td className="px-4 py-3 italic leading-relaxed text-text-muted">
                &ldquo;{row.quoted_jd}&rdquo;
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
