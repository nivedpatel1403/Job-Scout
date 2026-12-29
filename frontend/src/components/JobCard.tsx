import { ExternalLink, Bookmark, Check, Archive, RotateCcw } from "lucide-react";
import type { JobRecord } from "../api/types";
import { formatDisplayDate } from "../utils/formatDate";
import { ScoreBadge } from "./ScoreBadge";

interface JobCardProps {
  job: JobRecord;
  selected?: boolean;
  onSelect?: () => void;
  onSave?: () => void;
  onArchive?: () => void;
  onRestore?: () => void;
}

export function JobCard({
  job,
  selected = false,
  onSelect,
  onSave,
  onArchive,
  onRestore,
}: JobCardProps) {
  const isSaved = job.status !== "new" && job.status !== "skipped";
  const isArchived = job.status === "skipped";

  return (
    <article
      className={`neo-card rounded-2xl p-4 transition-colors ${
        selected
          ? "border-accent-lime/55 bg-bg-elevated/90"
          : "hover:border-accent-lime/35"
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          {onSelect ? (
            <button
              type="button"
              onClick={onSelect}
              className="text-left text-balance text-base font-semibold leading-snug text-text-primary hover:text-accent-lime"
            >
              {job.title}
            </button>
          ) : (
            <h3 className="text-balance text-base font-semibold leading-snug text-text-primary">
              {job.title}
            </h3>
          )}
          <p className="mt-1 text-xs tabular-nums text-text-muted">
            {job.company} · {job.work_mode} · {job.employment_type} · Added{" "}
            {formatDisplayDate(job.first_seen)}
          </p>
        </div>
        <div className="shrink-0 text-right">
          <ScoreBadge score={job.score} />
          <div className="mt-1 text-xs font-medium tabular-nums text-text-secondary">
            {job.salary}
          </div>
        </div>
      </div>

      {job.skills.length > 0 && (
        <div className="mt-2.5 flex flex-wrap gap-1.5">
          {job.skills.slice(0, 5).map((skill, idx) => (
            <span
              key={`${skill}-${idx}`}
              className="rounded-md border border-border-muted bg-bg-base/80 px-2 py-0.5 text-[11px] font-medium text-text-secondary"
            >
              {skill}
            </span>
          ))}
        </div>
      )}

      <p className="mt-2.5 line-clamp-2 text-pretty text-xs leading-relaxed text-text-secondary">
        {job.reason}
      </p>

      {(onSave || onArchive || onRestore || job.url) && (
        <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={job.url}
              target="_blank"
              rel="noreferrer"
              title={`Apply on ${job.company}`}
              className="btn-press inline-flex items-center gap-1.5 rounded-lg border border-accent-lime/40 bg-accent-lime/10 px-2.5 py-1.5 text-xs font-medium text-accent-lime hover:bg-accent-lime/20"
            >
              <span className="max-w-[11rem] truncate">Apply on {job.company}</span>
              <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
            </a>
            {onSave && !isArchived && (
              <button
                type="button"
                onClick={onSave}
                className="btn-press inline-flex items-center gap-1.5 rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1.5 text-xs font-medium text-text-secondary hover:text-text-primary"
              >
                {isSaved ? (
                  <>
                    <Check className="h-3 w-3 text-accent-lime" aria-hidden="true" />
                    <span>{job.status === "applied" ? "Applied" : "Saved"}</span>
                  </>
                ) : (
                  <>
                    <Bookmark className="h-3 w-3" aria-hidden="true" />
                    <span>Save</span>
                  </>
                )}
              </button>
            )}
          </div>

          {isArchived && onRestore ? (
            <button
              type="button"
              onClick={onRestore}
              aria-label={`Restore ${job.title}`}
              className="btn-press inline-flex items-center gap-1 rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1.5 text-xs font-medium text-text-secondary hover:text-accent-lime"
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
              <span>Restore</span>
            </button>
          ) : (
            onArchive && (
              <button
                type="button"
                onClick={onArchive}
                aria-label={`Archive ${job.title}`}
                title="Archive from feed (keeps CI dedupe)"
                className="btn-press inline-flex items-center gap-1 rounded-lg border border-border-muted bg-bg-card px-2.5 py-1.5 text-xs font-medium text-text-muted hover:text-text-primary"
              >
                <Archive className="h-3 w-3" aria-hidden="true" />
                <span>Archive</span>
              </button>
            )
          )}
        </div>
      )}
    </article>
  );
}
