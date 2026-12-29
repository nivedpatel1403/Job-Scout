import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Search,
  RefreshCw,
  ExternalLink,
  Bookmark,
  Copy,
  CheckCircle2,
  ArrowUpRight,
  Archive,
  RotateCcw,
} from "lucide-react";
import { apiClient } from "../api/client";
import { useDemoRevision } from "../api/useDemoStore";
import type { EligibilityStatus, JobRecord, JobStatus } from "../api/types";
import { ApplicationKitPanel } from "../components/ApplicationKitPanel";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EvidenceMatrix } from "../components/EvidenceMatrix";
import { JobCard } from "../components/JobCard";
import { ScoreBadge } from "../components/ScoreBadge";
import { useToast } from "../components/ToastContext";
import { formatDisplayDate } from "../utils/formatDate";

type StatusFilterValue = "active" | "all" | JobStatus;

export function JobsPage() {
  useDemoRevision();
  const { pushToast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const jobs = apiClient.getJobs();

  const [query, setQuery] = useState("");
  const [minScore, setMinScore] = useState(5.0);
  const [eligibility, setEligibility] = useState<"all" | EligibilityStatus>("all");
  const [workMode, setWorkMode] = useState<"all" | "Remote" | "Hybrid" | "On-site">("all");
  const [statusFilter, setStatusFilter] = useState<StatusFilterValue>("active");
  const [sortBy, setSortBy] = useState<"score" | "company">("score");
  const [generatingJobId, setGeneratingJobId] = useState<string | null>(null);
  const [bulkConfirmOpen, setBulkConfirmOpen] = useState(false);

  function handleArchiveJob(job: JobRecord) {
    const prevStatus = job.status;
    apiClient.updateJob(job.job_id, { status: "skipped" });
    pushToast(`Archived ${job.company}`, "info", {
      label: "Undo",
      onClick: () => apiClient.updateJob(job.job_id, { status: prevStatus }),
    });
  }

  function handleRestoreJob(job: JobRecord) {
    apiClient.updateJob(job.job_id, { status: "new" });
    pushToast(`Restored ${job.company} to Jobs Feed`, "success");
  }

  async function handleGenerateKit(jobId: string, company: string) {
    setGeneratingJobId(jobId);
    try {
      await apiClient.generateJobKit(jobId);
      pushToast(`Application kit generated for ${company}`, "success");
    } catch (err) {
      pushToast(
        err instanceof Error ? err.message : "Failed to generate application kit",
        "error"
      );
    } finally {
      setGeneratingJobId(null);
    }
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return jobs
      .filter((job) => {
        if (job.score < minScore) return false;
        if (eligibility !== "all" && job.eligibility !== eligibility) return false;
        if (workMode !== "all" && job.work_mode !== workMode) return false;
        if (statusFilter === "active") {
          if (job.status !== "new" && job.status !== "saved") return false;
        } else if (statusFilter !== "all" && job.status !== statusFilter) {
          return false;
        }
        if (q) {
          const hay = `${job.title} ${job.company} ${job.location} ${job.skills.join(" ")}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      })
      .sort((a, b) =>
        sortBy === "score" ? b.score - a.score : a.company.localeCompare(b.company)
      );
  }, [jobs, query, minScore, eligibility, workMode, statusFilter, sortBy]);

  const selectedParam = searchParams.get("selected");
  const selectedJob =
    filtered.find((j) => j.job_id === selectedParam) ??
    filtered.find((j) => j.assessment.length > 0) ??
    filtered[0] ??
    null;

  function handleSelectJob(jobId: string) {
    setSearchParams({ selected: jobId }, { replace: true });
  }

  async function handleCopyKit() {
    if (!selectedJob) return;
    const text = [
      `${selectedJob.title} — ${selectedJob.company}`,
      `Fit Summary: ${selectedJob.draft.fit_summary}`,
      "",
      "Tailored Bullets:",
      ...selectedJob.draft.tailored_bullets.map((b) => `• ${b}`),
      "",
      "Cover Note:",
      selectedJob.draft.cover_note,
    ].join("\n");
    try {
      await navigator.clipboard.writeText(text);
      pushToast("Full application kit copied to clipboard");
    } catch {
      pushToast("Clipboard unavailable — open Full Kit View to copy manually", "info");
    }
  }

  const unsavedFilteredIds = useMemo(
    () => filtered.filter((j) => j.status === "new").map((j) => j.job_id),
    [filtered]
  );

  async function handleConfirmBulkArchive() {
    setBulkConfirmOpen(false);
    if (unsavedFilteredIds.length === 0) return;
    try {
      const res = await apiClient.bulkUpdateStatus(unsavedFilteredIds, "skipped");
      pushToast(`Archived ${res.updatedCount} unseen postings (CI dedupe preserved)`, "info", {
        label: "Undo",
        onClick: () => void apiClient.bulkUpdateStatus(unsavedFilteredIds, "new"),
      });
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Bulk archive failed", "error");
    }
  }

  return (
    <div className="flex flex-col space-y-4 lg:min-h-0 lg:flex-1">
      <header className="flex shrink-0 flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
            Jobs Feed
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight text-text-primary">
            Jobs Feed
          </h1>
          <p className="mt-1 text-sm text-text-muted tabular-nums">
            {filtered.length} entry-level &amp; intern roles matching filters · High Fit ≥ 6.0
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={unsavedFilteredIds.length === 0}
            onClick={() => setBulkConfirmOpen(true)}
            className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-card px-3 py-2 text-xs font-medium text-text-secondary hover:text-text-primary disabled:opacity-45"
          >
            <Archive className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Archive Unsaved ({unsavedFilteredIds.length})</span>
          </button>
          <button
            type="button"
            onClick={async () => {
              try {
                const res = await apiClient.syncFromCI();
                pushToast(`Synced ${res.syncedCount} jobs from CI`, "success");
              } catch (err) {
                pushToast(err instanceof Error ? err.message : "CI sync failed", "error");
              }
            }}
            className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-3.5 py-2 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Refresh Feed</span>
          </button>
          <select
            aria-label="Sort jobs"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as "score" | "company")}
            className="rounded-xl border border-border-muted bg-bg-card px-3 py-2 text-xs font-medium text-text-secondary"
          >
            <option value="score">Sort: Score ↓</option>
            <option value="company">Sort: Company A–Z</option>
          </select>
        </div>
      </header>

      {/* Filter Bar */}
      <section aria-label="Job filters" className="neo-card grid shrink-0 grid-cols-1 gap-3 rounded-2xl p-4 md:grid-cols-12 md:items-end">
        <div className="md:col-span-4">
          <label htmlFor="jobs-search" className="block text-[11px] font-medium text-text-muted">
            Search
          </label>
          <div className="relative mt-1">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-text-muted"
              aria-hidden="true"
            />
            <input
              id="jobs-search"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search title, company, or skills..."
              className="w-full rounded-xl border border-border-muted bg-bg-base py-2 pr-3 pl-9 text-sm text-text-primary placeholder:text-text-muted"
            />
          </div>
        </div>

        <div className="md:col-span-2">
          <label htmlFor="jobs-min-score" className="block text-[11px] font-medium text-text-muted tabular-nums">
            Score: ≥ {minScore.toFixed(1)}
          </label>
          <input
            id="jobs-min-score"
            type="range"
            min={0}
            max={9}
            step={0.5}
            value={minScore}
            onChange={(e) => setMinScore(Number(e.target.value))}
            className="mt-2.5 w-full accent-accent-lime"
          />
        </div>

        <div className="md:col-span-2">
          <label htmlFor="jobs-eligibility" className="block text-[11px] font-medium text-text-muted">
            Eligibility
          </label>
          <select
            id="jobs-eligibility"
            value={eligibility}
            onChange={(e) => setEligibility(e.target.value as "all" | EligibilityStatus)}
            className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-xs text-text-primary"
          >
            <option value="all">All Eligibility</option>
            <option value="eligible">Eligible</option>
            <option value="uncertain">Uncertain</option>
            <option value="ineligible">Ineligible</option>
          </select>
        </div>

        <div className="md:col-span-2">
          <label htmlFor="jobs-work-mode" className="block text-[11px] font-medium text-text-muted">
            Work Mode
          </label>
          <select
            id="jobs-work-mode"
            value={workMode}
            onChange={(e) =>
              setWorkMode(e.target.value as "all" | "Remote" | "Hybrid" | "On-site")
            }
            className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-xs text-text-primary"
          >
            <option value="all">All Modes</option>
            <option value="Remote">Remote</option>
            <option value="Hybrid">Hybrid</option>
            <option value="On-site">On-site</option>
          </select>
        </div>

        <div className="md:col-span-2">
          <label htmlFor="jobs-status" className="block text-[11px] font-medium text-text-muted">
            Status
          </label>
          <select
            id="jobs-status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as StatusFilterValue)}
            className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-xs text-text-primary"
          >
            <option value="active">Active (New &amp; Saved)</option>
            <option value="all">All Statuses</option>
            <option value="new">New</option>
            <option value="saved">Saved</option>
            <option value="applied">Applied</option>
            <option value="interview">Interview</option>
            <option value="offer">Offer</option>
            <option value="rejected">Rejected</option>
            <option value="skipped">Archived / Skipped</option>
          </select>
        </div>
      </section>

      {/* Split Pane */}
      <div className="grid grid-cols-1 gap-5 lg:min-h-0 lg:flex-1 lg:grid-cols-12 lg:grid-rows-[minmax(0,1fr)]">
        <div className="pane-scroll min-w-0 space-y-2.5 lg:col-span-5 lg:h-full lg:min-h-0 lg:overflow-y-auto lg:pr-1.5">
          {filtered.length === 0 ? (
            <div className="neo-card rounded-2xl p-6 text-center">
              <p className="text-sm font-medium text-text-primary">
                No jobs match your active filters.
              </p>
              <button
                type="button"
                onClick={() => {
                  setQuery("");
                  setMinScore(0);
                  setEligibility("all");
                  setWorkMode("all");
                  setStatusFilter("all");
                }}
                className="btn-press mt-3 rounded-xl border border-accent-lime/50 bg-accent-lime/15 px-3.5 py-1.5 text-xs font-semibold text-accent-lime"
              >
                Clear All Filters
              </button>
            </div>
          ) : (
            filtered.map((job) => (
              <JobCard
                key={job.job_id}
                job={job}
                selected={selectedJob?.job_id === job.job_id}
                onSelect={() => handleSelectJob(job.job_id)}
                onSave={() => {
                  apiClient.updateJob(job.job_id, { status: "saved" });
                  pushToast(`Saved ${job.company} to Tracker`);
                }}
                onArchive={() => handleArchiveJob(job)}
                onRestore={() => handleRestoreJob(job)}
              />
            ))
          )}
        </div>

        <div className="min-w-0 lg:col-span-7 lg:h-full lg:min-h-0">
          {selectedJob ? (
            <div className="neo-card flex min-w-0 flex-col overflow-hidden rounded-2xl lg:h-full">
              <div className="shrink-0 space-y-3.5 border-b border-border-muted px-5 py-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <h2 className="text-balance text-lg font-bold leading-snug text-text-primary sm:text-xl">
                      {selectedJob.title} at {selectedJob.company}
                    </h2>
                    <p className="mt-1 text-xs tabular-nums text-text-muted">
                      {selectedJob.employment_type} · {selectedJob.work_mode} ·{" "}
                      {selectedJob.location} · {selectedJob.salary} · Added{" "}
                      {formatDisplayDate(selectedJob.first_seen)}
                    </p>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <ScoreBadge score={selectedJob.score} />
                    <Link
                      to={`/jobs/${encodeURIComponent(selectedJob.job_id)}`}
                      className="btn-press inline-flex items-center gap-1 rounded-xl border border-border-muted bg-bg-elevated px-2.5 py-1.5 text-xs font-medium text-text-primary hover:border-accent-lime/50 hover:text-accent-lime"
                    >
                      <span>Full Kit</span>
                      <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                    </Link>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <a
                    href={selectedJob.url}
                    target="_blank"
                    rel="noreferrer"
                    className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-3.5 py-1.5 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
                  >
                    <span>Apply on {selectedJob.company} ATS</span>
                    <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                  </a>

                  <button
                    type="button"
                    onClick={() => {
                      apiClient.updateJob(selectedJob.job_id, { status: "saved" });
                      pushToast(`Saved ${selectedJob.company} to Tracker`);
                    }}
                    className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-secondary hover:text-text-primary"
                  >
                    <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>
                      {selectedJob.status === "saved" ? "Saved in Tracker" : "Save"}
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={handleCopyKit}
                    className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-secondary hover:text-text-primary"
                  >
                    <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Copy Kit</span>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      apiClient.updateJob(selectedJob.job_id, { status: "applied" });
                      pushToast(`Marked ${selectedJob.company} as Applied`);
                    }}
                    className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-card px-3 py-1.5 text-xs font-medium text-text-secondary hover:border-accent-lime/50 hover:text-text-primary"
                  >
                    <CheckCircle2
                      className={`h-3.5 w-3.5 ${selectedJob.applied ? "text-accent-lime" : "text-text-muted"}`}
                      aria-hidden="true"
                    />
                    <span>{selectedJob.applied ? "Applied" : "Mark Applied"}</span>
                  </button>

                  {selectedJob.status === "skipped" ? (
                    <button
                      type="button"
                      onClick={() => handleRestoreJob(selectedJob)}
                      className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-accent-lime hover:border-accent-lime/50"
                    >
                      <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Restore</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => handleArchiveJob(selectedJob)}
                      className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-card px-3 py-1.5 text-xs font-medium text-text-muted hover:text-text-primary"
                    >
                      <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Archive</span>
                    </button>
                  )}
                </div>
              </div>

              <div className="pane-scroll min-h-0 flex-1 space-y-5 overflow-y-auto px-5 py-4">
                <section aria-label="Requirement evidence matrix" className="space-y-2.5">
                  <h3 className="text-sm font-semibold text-text-heading">
                    Requirement-by-Requirement Evidence Matrix
                  </h3>
                  <EvidenceMatrix
                    items={selectedJob.assessment}
                    generating={generatingJobId === selectedJob.job_id}
                    onGenerateKit={() =>
                      void handleGenerateKit(selectedJob.job_id, selectedJob.company)
                    }
                  />
                </section>

                <section aria-label="Application kit preview" className="space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-text-heading">
                      Application Kit Preview
                    </h3>
                    <Link
                      to={`/jobs/${encodeURIComponent(selectedJob.job_id)}`}
                      className="text-xs font-medium text-accent-lime hover:underline"
                    >
                      Open full bullets &amp; questions →
                    </Link>
                  </div>
                  <ApplicationKitPanel
                    draft={selectedJob.draft}
                    generating={generatingJobId === selectedJob.job_id}
                    onGenerateKit={() =>
                      void handleGenerateKit(selectedJob.job_id, selectedJob.company)
                    }
                    onUpdateCoverNote={(nextNote) =>
                      apiClient.updateJob(selectedJob.job_id, {
                        draft: { ...selectedJob.draft, cover_note: nextNote },
                      })
                    }
                  />
                </section>
              </div>
            </div>
          ) : (
            <div className="neo-card rounded-2xl p-6 text-sm text-text-muted">
              Select a job on the left to inspect requirement evidence and its tailored application kit.
            </div>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={bulkConfirmOpen}
        title="Archive Unsaved Postings?"
        description={`This archives ${unsavedFilteredIds.length} unseen (new) posting(s) from your active feed while keeping Saved and Applied jobs untouched. Archived jobs remain in seen.json so future CI runs will not re-send them, and can be restored anytime from Status → Archived / Skipped.`}
        confirmLabel={`Archive ${unsavedFilteredIds.length} Jobs`}
        onConfirm={() => void handleConfirmBulkArchive()}
        onCancel={() => setBulkConfirmOpen(false)}
      />
    </div>
  );
}
