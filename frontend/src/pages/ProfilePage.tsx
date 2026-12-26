import { useEffect, useRef, useState } from "react";
import { Upload, Plus, X, CheckCircle2 } from "lucide-react";
import { apiClient } from "../api/client";
import { useDemoRevision } from "../api/useDemoStore";
import type { ProfileData } from "../api/types";
import { useToast } from "../components/ToastContext";

export function ProfilePage() {
  const rev = useDemoRevision();
  const { pushToast } = useToast();
  const savedProfile = apiClient.getProfile();
  const [form, setForm] = useState<ProfileData>(() => structuredClone(savedProfile));
  const [newSkill, setNewSkill] = useState("");
  const [newProject, setNewProject] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!apiClient.isSampleMode() && savedProfile.name && !form.name) {
      setForm(structuredClone(savedProfile));
    }
  }, [rev, savedProfile, form.name]);

  async function handleFileSelected(file: File | undefined) {
    if (!file) return;
    try {
      const updated = await apiClient.parseResumeFile(file);
      setForm(structuredClone(updated));
      pushToast(`Parsed ${file.name}`, "success");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Resume parsing failed", "error");
    }
  }

  function addSkill() {
    const trimmed = newSkill.trim();
    if (!trimmed || form.core_skills.includes(trimmed)) return;
    setForm((f) => ({ ...f, core_skills: [...f.core_skills, trimmed] }));
    setNewSkill("");
  }

  function removeSkill(skill: string) {
    setForm((f) => ({
      ...f,
      core_skills: f.core_skills.filter((s) => s !== skill),
    }));
  }

  function addProject() {
    const trimmed = newProject.trim();
    if (!trimmed) return;
    setForm((f) => ({ ...f, notable_projects: [...f.notable_projects, trimmed] }));
    setNewProject("");
  }

  function removeProject(idx: number) {
    setForm((f) => ({
      ...f,
      notable_projects: f.notable_projects.filter((_, i) => i !== idx),
    }));
  }

  function handleSave() {
    apiClient.updateProfile(form);
    pushToast("Sample profile saved");
  }

  function handleDiscard() {
    setForm(structuredClone(apiClient.getProfile()));
    pushToast("Reverted unsaved profile changes", "info");
  }

  return (
    <div className="space-y-5">
      <header className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
            Profile &amp; Resume
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight text-text-primary">
            Candidate Profile &amp; Resume Parser
          </h1>
          <p className="mt-1 text-sm text-text-muted">
            Upload your resume (.pdf, .txt, .md) or edit structured profile.json fields used for screening
          </p>
        </div>
        <div className="text-xs text-text-muted tabular-nums">
          Last parsed: {form.last_parsed_at} · {form.core_skills.length} skills indexed
        </div>
      </header>

      {/* Resume Upload Dropzone */}
      <section aria-label="Resume upload" className="neo-card rounded-2xl border-dashed border-accent-lime/40 p-6 text-center">
        <input
          ref={fileRef}
          type="file"
          accept=".pdf,.txt,.md"
          className="sr-only"
          aria-label="Upload resume file"
          onChange={(e) => handleFileSelected(e.target.files?.[0])}
        />
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-accent-lime/40 bg-accent-lime/15 text-accent-lime">
          <Upload className="h-5 w-5" aria-hidden="true" />
        </div>
        <p className="mt-3 text-sm font-medium text-text-primary">
          Select a resume file (.pdf, .txt, .md) to extract profile fields
        </p>
        <p className="mt-1 text-xs text-text-muted">
          Supports PDF, TXT, MD · Parsed via configured LLM provider
        </p>
        <div className="mt-4 flex flex-wrap items-center justify-center gap-3">
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            className="btn-press rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
          >
            Upload Resume (.pdf, .txt, .md)
          </button>
          {form.resume_filename && (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-border-muted bg-bg-elevated px-3 py-1 text-xs text-text-secondary">
              <CheckCircle2 className="h-3.5 w-3.5 text-accent-lime" aria-hidden="true" />
              <span>{form.resume_filename} (sample)</span>
            </span>
          )}
        </div>
      </section>

      {/* 2-Column Structured Editor */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="space-y-5 lg:col-span-6">
          <section aria-label="Basic information" className="neo-card space-y-4 rounded-2xl p-5">
            <h2 className="text-base font-semibold text-text-heading">Basic Information</h2>

            <div>
              <label htmlFor="profile-name" className="block text-xs font-medium text-text-secondary">
                Full Name
              </label>
              <input
                id="profile-name"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
              />
            </div>

            <div>
              <label htmlFor="profile-title" className="block text-xs font-medium text-text-secondary">
                Current Title
              </label>
              <input
                id="profile-title"
                value={form.current_title}
                onChange={(e) => setForm({ ...form, current_title: e.target.value })}
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="profile-years" className="block text-xs font-medium text-text-secondary">
                  Years of Experience
                </label>
                <input
                  id="profile-years"
                  type="number"
                  min={0}
                  max={30}
                  value={form.years_experience}
                  onChange={(e) =>
                    setForm({ ...form, years_experience: Number(e.target.value) })
                  }
                  className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm tabular-nums text-text-primary"
                />
              </div>

              <div>
                <label htmlFor="profile-seniority" className="block text-xs font-medium text-text-secondary">
                  Seniority Level
                </label>
                <select
                  id="profile-seniority"
                  value={form.seniority}
                  onChange={(e) =>
                    setForm({
                      ...form,
                      seniority: e.target.value as ProfileData["seniority"],
                    })
                  }
                  className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
                >
                  <option value="intern">Intern</option>
                  <option value="entry">Entry-Level</option>
                  <option value="junior">Junior</option>
                  <option value="mid">Mid</option>
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="profile-targets" className="block text-xs font-medium text-text-secondary">
                Target Titles (comma-separated)
              </label>
              <input
                id="profile-targets"
                value={form.target_titles.join(", ")}
                onChange={(e) =>
                  setForm({
                    ...form,
                    target_titles: e.target.value
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean),
                  })
                }
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
              />
            </div>

            <div>
              <label htmlFor="profile-locations" className="block text-xs font-medium text-text-secondary">
                Target Locations (comma-separated)
              </label>
              <input
                id="profile-locations"
                value={form.target_locations.join(", ")}
                onChange={(e) =>
                  setForm({
                    ...form,
                    target_locations: e.target.value
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean),
                  })
                }
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
              />
            </div>
          </section>

          <section aria-label="Core skills" className="neo-card space-y-3 rounded-2xl p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-text-heading">
                Core Skills &amp; Technologies
              </h2>
              <span className="text-xs text-text-muted tabular-nums">
                {form.core_skills.length} skills
              </span>
            </div>

            <div className="flex flex-wrap gap-2">
              {form.core_skills.map((skill) => (
                <span
                  key={skill}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-accent-lime px-2.5 py-1 text-xs font-semibold text-bg-base"
                >
                  <span>{skill}</span>
                  <button
                    type="button"
                    onClick={() => removeSkill(skill)}
                    aria-label={`Remove skill ${skill}`}
                    className="rounded hover:bg-black/15"
                  >
                    <X className="h-3 w-3" aria-hidden="true" />
                  </button>
                </span>
              ))}
            </div>

            <div className="flex gap-2 pt-1">
              <input
                aria-label="Add new skill"
                value={newSkill}
                onChange={(e) => setNewSkill(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addSkill();
                  }
                }}
                placeholder="Add skill (e.g. Kubernetes)..."
                className="flex-1 rounded-xl border border-border-muted bg-bg-base px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted"
              />
              <button
                type="button"
                onClick={addSkill}
                className="btn-press inline-flex items-center gap-1 rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-primary hover:border-accent-lime/50"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Add Skill</span>
              </button>
            </div>
          </section>
        </div>

        <div className="space-y-5 lg:col-span-6">
          <section aria-label="Education and domains" className="neo-card space-y-4 rounded-2xl p-5">
            <h2 className="text-base font-semibold text-text-heading">
              Education &amp; Domains
            </h2>
            <div>
              <label htmlFor="profile-education" className="block text-xs font-medium text-text-secondary">
                Education Summary
              </label>
              <input
                id="profile-education"
                value={form.education}
                onChange={(e) => setForm({ ...form, education: e.target.value })}
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
              />
            </div>

            <div>
              <label htmlFor="profile-domains" className="block text-xs font-medium text-text-secondary">
                Domains (comma-separated)
              </label>
              <input
                id="profile-domains"
                value={form.domains.join(", ")}
                onChange={(e) =>
                  setForm({
                    ...form,
                    domains: e.target.value
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean),
                  })
                }
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
              />
            </div>
          </section>

          <section aria-label="Notable projects" className="neo-card space-y-3 rounded-2xl p-5">
            <h2 className="text-base font-semibold text-text-heading">Notable Projects</h2>
            <ul className="space-y-2.5">
              {form.notable_projects.map((proj, idx) => (
                <li
                  key={`${idx}-${proj.slice(0, 12)}`}
                  className="flex items-start justify-between gap-3 rounded-xl border border-border-muted bg-bg-base/70 p-3 text-xs leading-relaxed text-text-secondary"
                >
                  <span>{proj}</span>
                  <button
                    type="button"
                    onClick={() => removeProject(idx)}
                    aria-label={`Remove project ${idx + 1}`}
                    className="rounded p-1 text-text-muted hover:text-red-300"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>

            <div className="flex gap-2 pt-1">
              <input
                aria-label="Add notable project"
                value={newProject}
                onChange={(e) => setNewProject(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addProject();
                  }
                }}
                placeholder="Add a notable project bullet..."
                className="flex-1 rounded-xl border border-border-muted bg-bg-base px-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted"
              />
              <button
                type="button"
                onClick={addProject}
                className="btn-press inline-flex items-center gap-1 rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-primary hover:border-accent-lime/50"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Add Project</span>
              </button>
            </div>
          </section>
        </div>
      </div>

      {/* Bottom Save Bar */}
      <div className="glass-panel flex flex-wrap items-center justify-between gap-3 rounded-2xl px-5 py-3.5">
        <span className="text-xs text-text-secondary">
          Entry-level &amp; intern matching active (High Fit ≥ 6.0)
        </span>
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={handleDiscard}
            className="btn-press rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
          >
            Discard Changes
          </button>
          <button
            type="button"
            onClick={handleSave}
            className="btn-press rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
          >
            Save Profile (profile.json)
          </button>
        </div>
      </div>
    </div>
  );
}
