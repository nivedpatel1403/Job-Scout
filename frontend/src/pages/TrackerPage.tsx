import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Download, Plus, Search, X } from "lucide-react";
import { apiClient } from "../api/client";
import { useDemoRevision } from "../api/useDemoStore";
import type { JobRecord, JobStatus } from "../api/types";
import { ScoreBadge } from "../components/ScoreBadge";
import { useToast } from "../components/ToastContext";
import { formatDisplayDate } from "../utils/formatDate";

const COLUMNS: { status: JobStatus; label: string }[] = [
  { status: "saved", label: "Saved" },
  { status: "applied", label: "Applied" },
  { status: "interview", label: "Interview" },
  { status: "offer", label: "Offer" },
  { status: "rejected", label: "Rejected" },
];

export function TrackerPage() {
  useDemoRevision();
  const { pushToast } = useToast();
  const jobs = apiClient.getJobs();

  const [query, setQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState<"all" | "Internship" | "Full-Time">("all");
  const [addOpen, setAddOpen] = useState(false);
  const [editingNoteId, setEditingNoteId] = useState<string | null>(null);
  const [noteDraft, setNoteDraft] = useState("");

  // Add application form state
  const [company, setCompany] = useState("");
  const [title, setTitle] = useState("");
  const [location, setLocation] = useState("Bengaluru, India");
  const [url, setUrl] = useState("");
  const [newStatus, setNewStatus] = useState<JobStatus>("saved");
  const [newNotes, setNewNotes] = useState("");
  const [formError, setFormError] = useState("");

  const trackedJobs = useMemo(() => {
    const q = query.trim().toLowerCase();
    return jobs.filter((j) => {
      if (!COLUMNS.some((c) => c.status === j.status)) return false;
      if (typeFilter !== "all" && j.employment_type !== typeFilter) return false;
      if (q) {
        const hay = `${j.title} ${j.company} ${j.notes}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [jobs, query, typeFilter]);

  const byColumn = useMemo(() => {
    const map = new Map<JobStatus, JobRecord[]>();
    for (const c of COLUMNS) map.set(c.status, []);
    for (const job of trackedJobs) {
      map.get(job.status)?.push(job);
    }
    return map;
  }, [trackedJobs]);

  function handleExportCsv() {
    const header = [
      "job_id",
      "company",
      "title",
      "location",
      "score",
      "status",
      "emailed",
      "applied",
      "applied_on",
      "url",
      "notes",
    ];
    const escape = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const rows = trackedJobs.map((j) =>
      [
        j.job_id,
        j.company,
        j.title,
        j.location,
        j.score.toFixed(1),
        j.status,
        j.emailed,
        j.applied,
        j.applied_on ?? "",
        j.url,
        j.notes,
      ]
        .map(escape)
        .join(",")
    );
    const csv = [header.join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const href = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = href;
    a.download = "tracker.csv";
    a.click();
    URL.revokeObjectURL(href);
    pushToast(`Exported ${trackedJobs.length} rows to tracker.csv`);
  }

  function handleAddSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!company.trim() || !title.trim()) {
      setFormError("Company and role title are required.");
      return;
    }
    setFormError("");
    apiClient.addManualJob({
      company: company.trim(),
      title: title.trim(),
      location: location.trim(),
      url: url.trim(),
      status: newStatus,
      notes: newNotes.trim(),
    });
    pushToast(`Added ${company.trim()} — ${title.trim()} to ${newStatus}`);
    setCompany("");
    setTitle("");
    setUrl("");
    setNewNotes("");
    setAddOpen(false);
  }

  const interviewCount = byColumn.get("interview")?.length ?? 0;

  return (
    <div className="space-y-5">
      <header className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
            Job Scout Tracker
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight text-text-primary">
            Application Tracker
          </h1>
          <p className="mt-1 text-sm text-text-muted tabular-nums">
            Tracking {trackedJobs.length} entry-level applications · {interviewCount} active interviews · High Fit ≥ 6.0
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={handleExportCsv}
            className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-card px-3.5 py-2 text-xs font-medium text-text-secondary hover:border-accent-lime/50 hover:text-text-primary"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Export CSV</span>
          </button>

          <button
            type="button"
            onClick={() => setAddOpen(true)}
            className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Add Application</span>
          </button>

          <select
            aria-label="Filter by employment type"
            value={typeFilter}
            onChange={(e) =>
              setTypeFilter(e.target.value as "all" | "Internship" | "Full-Time")
            }
            className="rounded-xl border border-border-muted bg-bg-card px-3 py-2 text-xs text-text-secondary"
          >
            <option value="all">Level: Entry-Level (All)</option>
            <option value="Internship">Internships Only</option>
            <option value="Full-Time">Full-Time Entry</option>
          </select>

          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-text-muted"
              aria-hidden="true"
            />
            <input
              type="search"
              aria-label="Search tracked applications"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search role, company..."
              className="rounded-xl border border-border-muted bg-bg-card py-2 pr-3 pl-8 text-xs text-text-primary placeholder:text-text-muted"
            />
          </div>
        </div>
      </header>

      {/* 5-Column Kanban */}
      <section aria-label="Application pipeline columns" className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-5">
        {COLUMNS.map(({ status, label }) => {
          const colJobs = byColumn.get(status) ?? [];
          return (
            <div
              key={status}
              className="neo-card flex flex-col rounded-2xl p-3.5"
            >
              <div className="mb-3 flex items-center justify-between border-b border-border-muted/70 pb-2.5">
                <h2 className="text-sm font-semibold text-text-heading">{label}</h2>
                <span className="rounded-full border border-border-muted bg-bg-elevated px-2 py-0.5 text-xs font-semibold tabular-nums text-text-secondary">
                  {colJobs.length}
                </span>
              </div>

              <div className="space-y-3">
                {colJobs.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-border-muted p-4 text-center text-xs text-text-muted">
                    No roles in {label}
                  </p>
                ) : (
                  colJobs.map((job) => (
                    <article
                      key={job.job_id}
                      className="rounded-xl border border-border-muted bg-bg-elevated/70 p-3.5 space-y-2.5"
                    >
                      <div>
                        <Link
                          to={`/jobs/${encodeURIComponent(job.job_id)}`}
                          className="text-sm font-semibold text-text-primary hover:text-accent-lime"
                        >
                          {job.title}
                        </Link>
                        <p className="mt-0.5 text-[11px] tabular-nums text-text-muted">
                          {job.company} · {job.employment_type} ·{" "}
                          {job.applied_on
                            ? `${label}: ${formatDisplayDate(job.applied_on)}`
                            : `Added ${formatDisplayDate(job.first_seen)}`}
                        </p>
                      </div>

                      <ScoreBadge score={job.score} />

                      {editingNoteId === job.job_id ? (
                        <div className="space-y-1.5">
                          <textarea
                            aria-label={`Edit note for ${job.title}`}
                            rows={2}
                            value={noteDraft}
                            onChange={(e) => setNoteDraft(e.target.value)}
                            className="w-full rounded-lg border border-border-muted bg-bg-base p-2 text-xs text-text-primary"
                          />
                          <div className="flex justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => setEditingNoteId(null)}
                              className="rounded px-2 py-1 text-[11px] text-text-muted hover:text-text-primary"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                apiClient.updateJob(job.job_id, { notes: noteDraft });
                                setEditingNoteId(null);
                                pushToast("Note updated");
                              }}
                              className="rounded bg-accent-lime px-2.5 py-1 text-[11px] font-semibold text-bg-base"
                            >
                              Save
                            </button>
                          </div>
                        </div>
                      ) : (
                        <button
                          type="button"
                          onClick={() => {
                            setEditingNoteId(job.job_id);
                            setNoteDraft(job.notes);
                          }}
                          className="block w-full text-left text-xs leading-relaxed text-text-secondary hover:text-text-primary"
                        >
                          {job.notes || "Click to add application note..."}
                        </button>
                      )}

                      <div className="pt-1">
                        <label
                          htmlFor={`stage-${job.job_id}`}
                          className="sr-only"
                        >
                          Move {job.title} to stage
                        </label>
                        <select
                          id={`stage-${job.job_id}`}
                          value={job.status}
                          onChange={(e) => {
                            const next = e.target.value as JobStatus;
                            apiClient.updateJob(job.job_id, { status: next });
                            pushToast(`Moved ${job.company} to ${next}`);
                          }}
                          className="w-full rounded-lg border border-border-muted bg-bg-base px-2.5 py-1 text-[11px] font-medium text-text-secondary"
                        >
                          {COLUMNS.map((c) => (
                            <option key={c.status} value={c.status}>
                              Stage: {c.label}
                            </option>
                          ))}
                        </select>
                      </div>
                    </article>
                  ))
                )}
              </div>
            </div>
          );
        })}
      </section>

      {/* Add Application Modal */}
      {addOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-labelledby="add-app-title"
        >
          <div className="glass-panel w-full max-w-md rounded-2xl p-6">
            <div className="flex items-center justify-between">
              <h2 id="add-app-title" className="text-lg font-semibold text-text-primary">
                Add Application
              </h2>
              <button
                type="button"
                aria-label="Close modal"
                onClick={() => setAddOpen(false)}
                className="rounded-lg p-1.5 text-text-muted hover:text-text-primary"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={handleAddSubmit} className="mt-4 space-y-3">
              {formError && (
                <p role="alert" className="rounded-lg border border-status-red/50 bg-status-red/15 px-3 py-2 text-xs text-red-300">
                  {formError}
                </p>
              )}
              <div>
                <label htmlFor="add-company" className="block text-xs font-medium text-text-secondary">
                  Company *
                </label>
                <input
                  id="add-company"
                  value={company}
                  onChange={(e) => setCompany(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
                  placeholder="e.g. Razorpay"
                />
              </div>
              <div>
                <label htmlFor="add-title" className="block text-xs font-medium text-text-secondary">
                  Role Title *
                </label>
                <input
                  id="add-title"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
                  placeholder="e.g. Software Engineer Intern"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="add-location" className="block text-xs font-medium text-text-secondary">
                    Location
                  </label>
                  <input
                    id="add-location"
                    value={location}
                    onChange={(e) => setLocation(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
                  />
                </div>
                <div>
                  <label htmlFor="add-stage" className="block text-xs font-medium text-text-secondary">
                    Stage
                  </label>
                  <select
                    id="add-stage"
                    value={newStatus}
                    onChange={(e) => setNewStatus(e.target.value as JobStatus)}
                    className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
                  >
                    {COLUMNS.map((c) => (
                      <option key={c.status} value={c.status}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <div>
                <label htmlFor="add-url" className="block text-xs font-medium text-text-secondary">
                  Job URL
                </label>
                <input
                  id="add-url"
                  type="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
                  placeholder="https://..."
                />
              </div>
              <div>
                <label htmlFor="add-notes" className="block text-xs font-medium text-text-secondary">
                  Notes
                </label>
                <textarea
                  id="add-notes"
                  rows={2}
                  value={newNotes}
                  onChange={(e) => setNewNotes(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setAddOpen(false)}
                  className="btn-press rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-medium text-text-secondary"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn-press rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base"
                >
                  Add to Tracker
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
