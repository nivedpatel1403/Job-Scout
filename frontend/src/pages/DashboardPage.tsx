import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, Play, RefreshCw, Mail, Bookmark, Check, Archive } from "lucide-react";
import { apiClient } from "../api/client";
import { useDemoRevision } from "../api/useDemoStore";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ConsoleLogPanel } from "../components/ConsoleLogPanel";
import { ScoreBadge } from "../components/ScoreBadge";
import { ToggleSwitch } from "../components/ToggleSwitch";
import { useToast } from "../components/ToastContext";
import { formatDisplayDate } from "../utils/formatDate";

type QuickFilter = "all" | "high" | "intern" | "remote_blr";

export function DashboardPage() {
  useDemoRevision();
  const { pushToast } = useToast();
  const [filter, setFilter] = useState<QuickFilter>("all");
  const [sortBy, setSortBy] = useState<"score" | "recent">("score");
  const [digestConfirmOpen, setDigestConfirmOpen] = useState(false);

  const stats = apiClient.getStats();
  const jobs = apiClient.getJobs();
  const lastRun = apiClient.getLastRun();
  const config = apiClient.getConfig();

  const visibleJobs = useMemo(() => {
    const filtered = jobs.filter((job) => {
      if (
        job.status === "applied" ||
        job.status === "interview" ||
        job.status === "offer" ||
        job.status === "rejected" ||
        job.status === "skipped"
      ) {
        return false;
      }
      if (filter === "high") return job.score >= config.llm.score_threshold;
      if (filter === "intern") return job.employment_type === "Internship";
      if (filter === "remote_blr") {
        return (
          job.work_mode === "Remote" ||
          job.location.toLowerCase().includes("bengaluru") ||
          job.location.toLowerCase().includes("bangalore")
        );
      }
      return true;
    });

    return [...filtered]
      .sort((a, b) => (sortBy === "score" ? b.score - a.score : 0))
      .slice(0, 5);
  }, [jobs, filter, sortBy, config.llm.score_threshold]);

  async function handleSyncCI() {
    try {
      const res = await apiClient.syncFromCI();
      pushToast(`Synced ${res.syncedCount} jobs & drafts from CI (local status/notes preserved)`, "success");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "CI sync failed", "error");
    }
  }

  function handleRunScout() {
    const run = apiClient.runPipeline({
      mock: stats.mock_mode,
      send: false,
      internship: false,
      refresh: false,
      no_draft: false,
      limit: 25,
    });
    pushToast(
      `Pipeline started (${run.config.mock ? "Mock" : "Live"})`,
      "success"
    );
  }

  async function handleConfirmSendDigest() {
    setDigestConfirmOpen(false);
    try {
      const res = await apiClient.sendDigest();
      pushToast(`Digest sent (${res.sentCount} jobs) to ${res.recipient}`, "success");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Digest send failed", "error");
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
            Job Scout Dashboard
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight text-text-primary">
            Dashboard Overview
          </h1>
          <p className="mt-1 text-sm text-text-muted tabular-nums">
            Scanned {stats.scanned.toLocaleString()} postings across {stats.boards_count} boards ·{" "}
            {stats.high_fit} high-match entry-level roles · Last synced {stats.last_synced_at}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0 xl:flex-nowrap">
          <button
            type="button"
            onClick={handleSyncCI}
            className="btn-press btn-sync inline-flex items-center gap-2 rounded-xl border px-3.5 py-2 text-xs font-semibold text-text-primary hover:border-accent-lime/50"
          >
            <RefreshCw className="h-3.5 w-3.5 text-accent-lime" aria-hidden="true" />
            <span>Sync from CI</span>
          </button>

          <div className="inline-flex items-center gap-2.5 rounded-xl border border-border-muted bg-bg-card px-3 py-1.5 text-xs font-medium text-text-secondary">
            <ToggleSwitch
              id="dashboard-mock-toggle"
              checked={stats.mock_mode}
              onChange={(next) => {
                apiClient.setMockMode(next);
                pushToast(`Mock Mode ${next ? "ON" : "OFF"}`, "info");
              }}
              label="Toggle Mock Mode"
            />
            <span>Mock Mode {stats.mock_mode ? "ON" : "OFF"}</span>
          </div>

          <button
            type="button"
            onClick={handleRunScout}
            className="btn-press btn-lime inline-flex items-center gap-2 rounded-xl bg-accent-lime px-4 py-2 text-xs font-bold text-[#0b160f] hover:bg-accent-lime-hover"
          >
            <Play className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
            <span>Run Job Scout</span>
          </button>

          <button
            type="button"
            onClick={() => setDigestConfirmOpen(true)}
            className="btn-press inline-flex items-center gap-2 rounded-xl border border-border-muted bg-bg-elevated px-3.5 py-2 text-xs font-medium text-text-primary hover:border-accent-lime/50"
          >
            <Mail className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Send Digest</span>
          </button>
        </div>
      </header>

      {/* 5 Funnel Cards */}
      <section aria-label="Funnel metrics" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <div className="neo-card rounded-2xl p-4">
          <div className="text-xs font-medium text-text-muted">Scanned</div>
          <div className="mt-1.5 text-3xl font-bold tabular-nums text-text-primary">
            {stats.scanned.toLocaleString()}
          </div>
          <div className="mt-1 text-xs text-text-muted tabular-nums">
            +{stats.scanned_delta} today · {stats.boards_count} boards
          </div>
        </div>

        <div className="neo-card rounded-2xl p-4">
          <div className="text-xs font-medium text-text-muted">Prefiltered</div>
          <div className="mt-1.5 text-3xl font-bold tabular-nums text-text-primary">
            {stats.prefiltered}
          </div>
          <div className="mt-1 text-xs text-text-muted tabular-nums">
            {((stats.prefiltered / stats.scanned) * 100).toFixed(1)}% · Entry-Level
          </div>
        </div>

        <div className="neo-card rounded-2xl p-4">
          <div className="text-xs font-medium text-text-muted">New Matches</div>
          <div className="mt-1.5 text-3xl font-bold tabular-nums text-text-primary">
            {stats.new_matches}
          </div>
          <div className="mt-1 text-xs text-text-muted">Pending review</div>
        </div>

        <div className="neo-card rounded-2xl border-accent-lime/40 bg-bg-elevated/80 p-4">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-text-secondary">
              High Fit (≥ {config.llm.score_threshold.toFixed(1)})
            </span>
            <span className="rounded-full bg-accent-lime px-2 py-0.5 text-[10px] font-bold text-bg-base">
              High Fit
            </span>
          </div>
          <div className="mt-1.5 text-3xl font-bold tabular-nums text-accent-lime">
            {stats.high_fit}
          </div>
          <div className="mt-1 text-xs text-text-secondary">Ready for kit review</div>
        </div>

        <div className="neo-card rounded-2xl p-4">
          <div className="text-xs font-medium text-text-muted">Applied</div>
          <div className="mt-1.5 text-3xl font-bold tabular-nums text-text-primary">
            {stats.applied_total}
          </div>
          <div className="mt-1 text-xs text-text-muted tabular-nums">
            {stats.interview_count} Interview · {stats.applied_count} Applied · {stats.offer_count} Offer
          </div>
        </div>
      </section>

      {/* Top Entry-Level Matches */}
      <section aria-label="Top entry-level matches" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-text-heading">
            Top Entry-Level Matches (Scores ≥ 5.0 · High Fit ≥ {config.llm.score_threshold.toFixed(1)})
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                ["all", "All Matches"],
                ["high", `High Fit (≥ ${config.llm.score_threshold.toFixed(1)})`],
                ["intern", "Internships"],
                ["remote_blr", "Remote & Bengaluru"],
              ] as [QuickFilter, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setFilter(key)}
                className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                  filter === key
                    ? "border-accent-lime bg-accent-lime/15 text-accent-lime"
                    : "border-border-muted bg-bg-card text-text-secondary hover:text-text-primary"
                }`}
              >
                {label}
              </button>
            ))}

            <select
              aria-label="Sort top matches"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as "score" | "recent")}
              className="rounded-full border border-border-muted bg-bg-card px-3 py-1 text-xs font-medium text-text-secondary"
            >
              <option value="score">Sort: Score ↓</option>
              <option value="recent">Sort: Recent</option>
            </select>
          </div>
        </div>

        <div className="space-y-2.5">
          {visibleJobs.map((job, idx) => {
            const isSaved = job.status !== "new" && job.status !== "skipped";
            return (
              <article
                key={job.job_id}
                className={`neo-card flex flex-col gap-4 rounded-2xl p-4 lg:flex-row lg:items-center lg:justify-between ${
                  idx === 0 ? "border-accent-lime/55" : ""
                }`}
              >
                <div className="min-w-0 flex-1 space-y-2">
                  <div>
                    <Link
                      to={`/jobs/${encodeURIComponent(job.job_id)}`}
                      className="text-base font-semibold text-text-primary hover:text-accent-lime"
                    >
                      {job.title}
                    </Link>
                    <p className="text-xs tabular-nums text-text-muted">
                      {job.company} · {job.location} ({job.work_mode}) · Added{" "}
                      {formatDisplayDate(job.first_seen)}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {job.skills.slice(0, 3).map((skill, idx) => (
                      <span
                        key={`${skill}-${idx}`}
                        className="rounded-md border border-border-muted bg-bg-base/80 px-2 py-0.5 text-[11px] font-medium text-text-secondary"
                      >
                        {skill}
                      </span>
                    ))}
                    <span className="rounded-md border border-border-muted bg-bg-base/80 px-2 py-0.5 text-[11px] font-medium text-text-muted">
                      {job.experience_label}
                    </span>
                  </div>
                </div>

                <div className="flex shrink-0 flex-col items-start gap-1 lg:items-end">
                  <ScoreBadge score={job.score} />
                  <span className="text-xs font-medium tabular-nums text-text-secondary">
                    {job.salary} · {job.employment_type}
                  </span>
                </div>

                <div className="min-w-0 flex-1 border-t border-border-muted/60 pt-3 lg:border-t-0 lg:border-l lg:pl-4 lg:pt-0">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-text-muted">
                    AI Fit Summary
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-text-secondary">
                    {job.reason}
                  </p>
                </div>

                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <Link
                    to={`/jobs?selected=${encodeURIComponent(job.job_id)}`}
                    className="btn-press rounded-lg border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-secondary hover:border-accent-lime/50 hover:text-text-primary"
                  >
                    View Evidence Matrix
                  </Link>
                  <a
                    href={job.url}
                    target="_blank"
                    rel="noreferrer"
                    className="btn-press inline-flex items-center gap-1 rounded-lg border border-accent-lime/40 bg-accent-lime/10 px-3 py-1.5 text-xs font-medium text-accent-lime hover:bg-accent-lime/20"
                  >
                    <span>Apply</span>
                    <ExternalLink className="h-3 w-3" aria-hidden="true" />
                  </a>
                  <button
                    type="button"
                    onClick={() => {
                      if (!isSaved) {
                        apiClient.updateJob(job.job_id, { status: "saved" });
                        pushToast(`Saved ${job.company} — ${job.title} to Tracker`);
                      }
                    }}
                    className="btn-press inline-flex items-center gap-1 rounded-lg border border-border-muted bg-bg-card px-3 py-1.5 text-xs font-medium text-text-secondary hover:text-text-primary"
                  >
                    {isSaved ? (
                      <>
                        <Check className="h-3 w-3 text-accent-lime" aria-hidden="true" />
                        <span>{job.status}</span>
                      </>
                    ) : (
                      <>
                        <Bookmark className="h-3 w-3" aria-hidden="true" />
                        <span>Save</span>
                      </>
                    )}
                  </button>
                  <button
                    type="button"
                    aria-label={`Archive ${job.title}`}
                    title="Archive from dashboard (keeps CI dedupe)"
                    onClick={() => {
                      const prev = job.status;
                      apiClient.updateJob(job.job_id, { status: "skipped" });
                      pushToast(`Archived ${job.company}`, "info", {
                        label: "Undo",
                        onClick: () => apiClient.updateJob(job.job_id, { status: prev }),
                      });
                    }}
                    className="btn-press inline-flex items-center gap-1 rounded-lg border border-border-muted bg-bg-card px-2.5 py-1.5 text-xs font-medium text-text-muted hover:text-text-primary"
                  >
                    <Archive className="h-3 w-3" aria-hidden="true" />
                    <span>Archive</span>
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* Pipeline Activity Console */}
      <section aria-label="Pipeline activity" className="neo-card space-y-3 rounded-2xl p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-text-heading">
            Pipeline Activity · {lastRun.config.mock ? "Mock Mode Active" : "Live Mode"}
          </h2>
          <span className="text-xs tabular-nums text-text-muted">
            Last run {formatDisplayDate(lastRun.started_at)} · {lastRun.duration_label}
          </span>
        </div>
        <ConsoleLogPanel logs={lastRun.logs} maxHeightClass="max-h-64" />
      </section>

      <ConfirmDialog
        open={digestConfirmOpen}
        title="Send Email Digest?"
        description={`This will send the high-fit digest (score ≥ ${config.llm.score_threshold.toFixed(1)}) to your configured recipient (${apiClient.getProviderHealth().mail_to}). Confirm to proceed.`}
        confirmLabel="Confirm & Send Digest"
        onConfirm={handleConfirmSendDigest}
        onCancel={() => setDigestConfirmOpen(false)}
      />
    </div>
  );
}
