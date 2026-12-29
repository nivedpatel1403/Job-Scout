import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ChevronRight,
  ExternalLink,
  Bookmark,
  CheckCircle2,
  StickyNote,
  Archive,
  RotateCcw,
} from "lucide-react";
import { apiClient } from "../api/client";
import { useDemoRevision } from "../api/useDemoStore";
import { ApplicationKitPanel } from "../components/ApplicationKitPanel";
import { EvidenceMatrix } from "../components/EvidenceMatrix";
import { JobCard } from "../components/JobCard";
import { ScoreBadge } from "../components/ScoreBadge";
import { useToast } from "../components/ToastContext";
import { formatDisplayDate } from "../utils/formatDate";

export function JobDetailPage() {
  useDemoRevision();
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { pushToast } = useToast();

  const jobs = apiClient.getJobs();
  const decodedId = id ? decodeURIComponent(id) : "";
  const activeJob = apiClient.getJob(decodedId) ?? jobs[0];
  const [activeTab, setActiveTab] = useState<"evidence" | "kit">("kit");
  const [noteOpen, setNoteOpen] = useState(false);
  const [noteText, setNoteText] = useState(activeJob?.notes ?? "");
  const [generating, setGenerating] = useState(false);

  async function handleGenerateKit() {
    if (!activeJob) return;
    setGenerating(true);
    try {
      await apiClient.generateJobKit(activeJob.job_id);
      pushToast(`Application kit generated for ${activeJob.company}`, "success");
    } catch (err) {
      pushToast(
        err instanceof Error ? err.message : "Failed to generate application kit",
        "error"
      );
    } finally {
      setGenerating(false);
    }
  }

  if (!activeJob) {
    return (
      <div className="neo-card rounded-2xl p-6 text-sm text-text-muted">
        No jobs available.
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <header className="space-y-1">
        <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-text-muted">
          <Link to="/jobs" className="hover:text-accent-lime">
            Jobs Feed
          </Link>
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="text-text-secondary">Detail View</span>
        </nav>
        <h1 className="text-3xl font-bold tracking-tight text-text-primary">
          Entry-Level Jobs · Application Kit
        </h1>
        <p className="text-sm text-text-muted">
          Deep link view for tailored resume bullets, cover note, and requirement evidence
        </p>
      </header>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="min-w-0 space-y-3 lg:col-span-4">
          {jobs.slice(0, 6).map((job) => (
            <JobCard
              key={job.job_id}
              job={job}
              selected={job.job_id === activeJob.job_id}
              onSelect={() => {
                setNoteText(job.notes);
                navigate(`/jobs/${encodeURIComponent(job.job_id)}`);
              }}
            />
          ))}
        </div>

        <div className="min-w-0 lg:col-span-8">
          <div className="neo-card min-w-0 space-y-5 overflow-hidden rounded-2xl p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-2xl font-bold text-text-primary">
                  {activeJob.title}
                </h2>
                <p className="mt-1 text-xs tabular-nums text-text-muted">
                  {activeJob.company} · {activeJob.employment_type} · {activeJob.experience_label} ·{" "}
                  {activeJob.work_mode} · {activeJob.salary} · Posted {formatDisplayDate(activeJob.first_seen)}
                </p>
              </div>
              <ScoreBadge score={activeJob.score} />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <a
                href={activeJob.url}
                target="_blank"
                rel="noreferrer"
                className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
              >
                <span>Apply on {activeJob.company} ATS</span>
                <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
              </a>
              <button
                type="button"
                onClick={() => {
                  apiClient.updateJob(activeJob.job_id, { status: "saved" });
                  pushToast(`Saved ${activeJob.company} to Tracker`);
                }}
                className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-3.5 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
              >
                <Bookmark className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{activeJob.status === "saved" ? "Saved" : "Save to Tracker"}</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  apiClient.updateJob(activeJob.job_id, { status: "applied" });
                  pushToast(`Marked ${activeJob.company} as Applied`);
                }}
                className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-3.5 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
              >
                <CheckCircle2 className="h-3.5 w-3.5 text-accent-lime" aria-hidden="true" />
                <span>{activeJob.applied ? "Applied" : "Mark Applied"}</span>
              </button>
              <button
                type="button"
                onClick={() => setNoteOpen((o) => !o)}
                className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-card px-3.5 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
              >
                <StickyNote className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{noteOpen ? "Hide Note" : "Add Note"}</span>
              </button>
              {activeJob.status === "skipped" ? (
                <button
                  type="button"
                  onClick={() => {
                    apiClient.updateJob(activeJob.job_id, { status: "new" });
                    pushToast(`Restored ${activeJob.company} to Jobs Feed`, "success");
                  }}
                  className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-3.5 py-2 text-xs font-medium text-accent-lime hover:border-accent-lime/50"
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Restore</span>
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    const prev = activeJob.status;
                    apiClient.updateJob(activeJob.job_id, { status: "skipped" });
                    pushToast(`Archived ${activeJob.company}`, "info", {
                      label: "Undo",
                      onClick: () => apiClient.updateJob(activeJob.job_id, { status: prev }),
                    });
                  }}
                  className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-card px-3.5 py-2 text-xs font-medium text-text-muted hover:text-text-primary"
                >
                  <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Archive</span>
                </button>
              )}
            </div>

            {noteOpen && (
              <div className="rounded-xl border border-border-muted bg-bg-base/60 p-3.5">
                <label
                  htmlFor="detail-job-note"
                  className="block text-xs font-medium text-text-secondary"
                >
                  Personal Application Note
                </label>
                <textarea
                  id="detail-job-note"
                  rows={2}
                  value={noteText}
                  onChange={(e) => setNoteText(e.target.value)}
                  className="mt-1.5 w-full rounded-lg border border-border-muted bg-bg-card p-2.5 text-xs text-text-primary"
                  placeholder="Add referral contact, interview prep, or follow-up reminder..."
                />
                <div className="mt-2 flex justify-end">
                  <button
                    type="button"
                    onClick={() => {
                      apiClient.updateJob(activeJob.job_id, { notes: noteText });
                      pushToast("Note saved");
                    }}
                    className="btn-press rounded-lg bg-accent-lime px-3 py-1 text-xs font-semibold text-bg-base"
                  >
                    Save Note
                  </button>
                </div>
              </div>
            )}

            {/* Tabs */}
            <div role="tablist" aria-label="Job detail sections" className="grid grid-cols-2 border-b border-border-muted">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "evidence"}
                onClick={() => setActiveTab("evidence")}
                className={`border-b-2 px-4 py-2.5 text-xs font-semibold transition-colors ${
                  activeTab === "evidence"
                    ? "border-accent-lime text-accent-lime"
                    : "border-transparent text-text-muted hover:text-text-primary"
                }`}
              >
                Evidence Matrix
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "kit"}
                onClick={() => setActiveTab("kit")}
                className={`border-b-2 px-4 py-2.5 text-xs font-semibold transition-colors ${
                  activeTab === "kit"
                    ? "border-accent-lime text-accent-lime"
                    : "border-transparent text-text-muted hover:text-text-primary"
                }`}
              >
                Application Kit
              </button>
            </div>

            {activeTab === "evidence" ? (
              <EvidenceMatrix
                items={activeJob.assessment}
                generating={generating}
                onGenerateKit={() => void handleGenerateKit()}
              />
            ) : (
              <ApplicationKitPanel
                draft={activeJob.draft}
                generating={generating}
                onGenerateKit={() => void handleGenerateKit()}
                onUpdateCoverNote={(nextNote) =>
                  apiClient.updateJob(activeJob.job_id, {
                    draft: { ...activeJob.draft, cover_note: nextNote },
                  })
                }
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
