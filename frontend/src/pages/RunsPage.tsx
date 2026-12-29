import { useState } from "react";
import { Link } from "react-router-dom";
import { Play, CalendarClock, X } from "lucide-react";
import { apiClient } from "../api/client";
import { useDemoRevision } from "../api/useDemoStore";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ConsoleLogPanel } from "../components/ConsoleLogPanel";
import { ScoreBadge } from "../components/ScoreBadge";
import { ToggleSwitch } from "../components/ToggleSwitch";
import { useToast } from "../components/ToastContext";
import { formatDisplayDate } from "../utils/formatDate";

export function RunsPage() {
  useDemoRevision();
  const { pushToast } = useToast();
  const lastRun = apiClient.getLastRun();
  const jobs = apiClient.getJobs();

  // Safe defaults: mock ON, send OFF
  const [mock, setMock] = useState(true);
  const [send, setSend] = useState(false);
  const [internship, setInternship] = useState(false);
  const [refresh, setRefresh] = useState(false);
  const [noDraft, setNoDraft] = useState(false);
  const [limit, setLimit] = useState(25);
  const [sendConfirmOpen, setSendConfirmOpen] = useState(false);
  const [scheduleOpen, setScheduleOpen] = useState(false);

  const matchedJobs = jobs.filter((j) => lastRun.matched_job_ids.includes(j.job_id)).slice(0, 5);

  function executeRun() {
    const res = apiClient.runPipeline({
      mock,
      send,
      internship,
      refresh,
      no_draft: noDraft,
      limit: Math.max(1, Math.min(100, limit || 25)),
    });
    pushToast(
      `Pipeline run completed (${res.config.mock ? "Mock" : "Live"}): ${res.matched_job_ids.length} matches`
    );
  }

  function handleStartClick() {
    if (send) {
      setSendConfirmOpen(true);
      return;
    }
    executeRun();
  }

  return (
    <div className="space-y-5">
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
            Pipeline Runner &amp; Logs
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight text-text-primary">
            Pipeline Runs
          </h1>
          <p className="mt-1 text-sm text-text-muted">
            Execute ATS board fetching, deterministic prefiltering, and evidence screening
          </p>
        </div>

        <div className="flex flex-col items-start gap-1 sm:items-end">
          <span className="inline-flex items-center gap-2 rounded-full border border-accent-lime/40 bg-accent-lime/15 px-3 py-1 text-xs font-semibold text-accent-lime">
            <span className="h-2 w-2 rounded-full bg-accent-lime" aria-hidden="true" />
            <span>PIPELINE IDLE</span>
          </span>
          <span className="text-xs text-text-muted tabular-nums">
            Last Run: {formatDisplayDate(lastRun.started_at)} · Duration: {lastRun.duration_label}
          </span>
        </div>
      </header>

      {/* Run Configuration */}
      <section aria-label="Run configuration" className="neo-card rounded-2xl p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-text-heading">Run Configuration</h2>
          <button
            type="button"
            onClick={() => setScheduleOpen(true)}
            className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-secondary hover:text-text-primary"
          >
            <CalendarClock className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Configure Schedules</span>
          </button>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
          <div className="flex items-center justify-between gap-2 rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2.5">
            <div>
              <div className="text-xs font-semibold text-text-primary">Mock Mode</div>
              <div className="text-[11px] text-text-muted">--mock</div>
            </div>
            <ToggleSwitch id="run-mock" checked={mock} onChange={setMock} label="Mock Mode" />
          </div>

          <div className="flex items-center justify-between gap-2 rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2.5">
            <div>
              <div className="text-xs font-semibold text-text-primary">Send Digest</div>
              <div className="text-[11px] text-text-muted">--send</div>
            </div>
            <ToggleSwitch id="run-send" checked={send} onChange={setSend} label="Send Email Digest" />
          </div>

          <div className="flex items-center justify-between gap-2 rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2.5">
            <div>
              <div className="text-xs font-semibold text-text-primary">Internship</div>
              <div className="text-[11px] text-text-muted">--internship</div>
            </div>
            <ToggleSwitch
              id="run-internship"
              checked={internship}
              onChange={setInternship}
              label="Internship Mode"
            />
          </div>

          <div className="flex items-center justify-between gap-2 rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2.5">
            <div>
              <div className="text-xs font-semibold text-text-primary">Refresh Cache</div>
              <div className="text-[11px] text-text-muted">--refresh</div>
            </div>
            <ToggleSwitch id="run-refresh" checked={refresh} onChange={setRefresh} label="Refresh Cache" />
          </div>

          <div className="rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2">
            <label htmlFor="run-limit" className="block text-[11px] font-medium text-text-muted">
              Limit (--limit)
            </label>
            <input
              id="run-limit"
              type="number"
              min={1}
              max={100}
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="mt-0.5 w-full bg-transparent text-sm font-semibold tabular-nums text-text-primary focus:outline-none"
            />
          </div>

          <div className="flex flex-col justify-center gap-1.5">
            <button
              type="button"
              onClick={handleStartClick}
              className="btn-press inline-flex h-full min-h-[44px] items-center justify-center gap-2 rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
            >
              <Play className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
              <span>Start Pipeline Run</span>
            </button>
            <label className="flex items-center gap-1.5 text-[11px] text-text-muted">
              <input
                type="checkbox"
                checked={noDraft}
                onChange={(e) => setNoDraft(e.target.checked)}
                className="accent-accent-lime"
              />
              <span>Skip drafting (--no-draft)</span>
            </label>
          </div>
        </div>
      </section>

      {/* Drop Funnel Counters */}
      <section aria-label="Prefilter drop breakdown" className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="neo-card rounded-2xl p-4">
          <div className="text-xs font-medium text-text-muted">Title Dropped</div>
          <div className="mt-1 text-3xl font-bold tabular-nums text-text-primary">
            {lastRun.drops.title_dropped}
          </div>
          <div className="mt-1 text-xs text-text-muted">Senior / irrelevant titles</div>
        </div>

        <div className="neo-card rounded-2xl p-4">
          <div className="text-xs font-medium text-text-muted">Location Dropped</div>
          <div className="mt-1 text-3xl font-bold tabular-nums text-text-primary">
            {lastRun.drops.location_dropped}
          </div>
          <div className="mt-1 text-xs text-text-muted">Outside target regions</div>
        </div>

        <div className="neo-card rounded-2xl p-4">
          <div className="text-xs font-medium text-text-muted">Stale Dropped</div>
          <div className="mt-1 text-3xl font-bold tabular-nums text-text-primary">
            {lastRun.drops.stale_dropped}
          </div>
          <div className="mt-1 text-xs text-text-muted">Older than max_age_days</div>
        </div>

        <div className="neo-card rounded-2xl border-accent-lime/55 bg-bg-elevated/80 p-4">
          <div className="text-xs font-medium text-text-secondary">Passed Prefilter</div>
          <div className="mt-1 text-3xl font-bold tabular-nums text-accent-lime">
            {lastRun.drops.passed_prefilter}
          </div>
          <div className="mt-1 text-xs text-text-secondary">Eligible for AI screening</div>
        </div>
      </section>

      {/* Console Log */}
      <section aria-label="Console log output" className="neo-card space-y-3 rounded-2xl p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-text-heading">
            Console Log · Run Output
          </h2>
          <span className="text-xs font-medium text-accent-lime">READY</span>
        </div>
        <ConsoleLogPanel logs={lastRun.logs} maxHeightClass="max-h-80" />
      </section>

      {/* Newly Scored Matches */}
      <section aria-label="Newly scored matches from last run" className="space-y-3">
        <h2 className="text-sm font-semibold text-text-heading">
          Newly Scored Matches from Last Run (High Fit ≥ 6.0)
        </h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {matchedJobs.map((job) => (
            <Link
              key={job.job_id}
              to={`/jobs/${encodeURIComponent(job.job_id)}`}
              className="neo-card block rounded-2xl p-3.5 transition-colors hover:border-accent-lime/50"
            >
              <div className="line-clamp-1 text-sm font-semibold text-text-primary">
                {job.title}
              </div>
              <div className="mt-0.5 text-xs text-text-muted">
                {job.company} · {job.work_mode}
              </div>
              <div className="mt-2.5">
                <ScoreBadge score={job.score} />
              </div>
              <div className="mt-2 text-xs font-medium tabular-nums text-text-secondary">
                {job.salary}
              </div>
            </Link>
          ))}
        </div>
      </section>

      <ConfirmDialog
        open={sendConfirmOpen}
        title="Run Pipeline & Send Email Digest?"
        description="Send Email Digest (--send) is enabled. Confirm to run the pipeline and dispatch the digest email."
        confirmLabel="Run & Send Digest"
        onConfirm={() => {
          setSendConfirmOpen(false);
          executeRun();
        }}
        onCancel={() => setSendConfirmOpen(false)}
      />

      {scheduleOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="schedule-modal-title"
        >
          <div className="glass-panel w-full max-w-md rounded-2xl p-6">
            <div className="flex items-center justify-between">
              <h2 id="schedule-modal-title" className="text-lg font-semibold text-text-primary">
                Automated Daily Schedule
              </h2>
              <button
                type="button"
                aria-label="Close schedule info"
                onClick={() => setScheduleOpen(false)}
                className="rounded-lg p-1.5 text-text-muted hover:text-text-primary"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>
            <p className="mt-3 text-sm leading-relaxed text-text-secondary">
              Daily automated runs are managed via GitHub Actions in{" "}
              <code className="rounded bg-bg-base px-1.5 py-0.5 text-accent-lime">
                .github/workflows/daily.yml
              </code>{" "}
              at <strong>06:00 IST</strong> (<code className="text-text-primary">30 0 * * *</code>).
            </p>
            <div className="mt-5 flex justify-end">
              <button
                type="button"
                onClick={() => setScheduleOpen(false)}
                className="btn-press rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base"
              >
                Got it
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
