import { useEffect, useState } from "react";
import { Check, Plus, RotateCcw, X } from "lucide-react";
import { apiClient } from "../api/client";
import { useDemoRevision } from "../api/useDemoStore";
import type { AppConfig, CompanyBoard } from "../api/types";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ToggleSwitch } from "../components/ToggleSwitch";
import { useToast } from "../components/ToastContext";

type SettingsTab = "filters" | "boards" | "providers" | "smtp";

export function SettingsPage() {
  const rev = useDemoRevision();
  const { pushToast } = useToast();
  const [tab, setTab] = useState<SettingsTab>("filters");
  const liveConfig = apiClient.getConfig();
  const [config, setConfig] = useState<AppConfig>(() => structuredClone(liveConfig));
  const [resetOpen, setResetOpen] = useState(false);

  useEffect(() => {
    if (!apiClient.isSampleMode() && liveConfig.filters.include_titles.length > 0 && config.filters.include_titles.length === 0) {
      setConfig(structuredClone(liveConfig));
    }
  }, [rev, liveConfig, config.filters.include_titles.length]);

  // Add pattern / location / board inputs
  const [newInclude, setNewInclude] = useState("");
  const [newExclude, setNewExclude] = useState("");
  const [newLocation, setNewLocation] = useState("");
  const [boardSlug, setBoardSlug] = useState("");
  const [boardCompany, setBoardCompany] = useState("");
  const [boardAts, setBoardAts] = useState<CompanyBoard["ats"]>("greenhouse");

  const boards = apiClient.getCompanies();
  const health = apiClient.getProviderHealth();

  function handleSave() {
    apiClient.updateConfig(config);
    pushToast("Configuration saved (config.yaml backup created in live mode)");
  }

  function handleResetConfirm() {
    const fresh = apiClient.resetConfig();
    setConfig(structuredClone(fresh));
    setResetOpen(false);
    pushToast("Configuration reset to defaults", "info");
  }

  function handleAddBoard(e: React.FormEvent) {
    e.preventDefault();
    if (!boardSlug.trim() || !boardCompany.trim()) return;
    apiClient.addCompanyBoard({
      ats: boardAts,
      slug: boardSlug.trim().toLowerCase(),
      company: boardCompany.trim(),
    });
    pushToast(`Added ${boardCompany.trim()} (${boardAts})`);
    setBoardSlug("");
    setBoardCompany("");
  }

  return (
    <div className="space-y-5">
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
            Job Scout Settings
          </p>
          <h1 className="mt-1 text-3xl font-bold tracking-tight text-text-primary">
            Settings &amp; Configuration
          </h1>
          <p className="mt-1 text-sm text-text-muted">
            Manage matching filters, ATS boards, feeds, and non-secret provider status
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={handleSave}
            className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
          >
            <Check className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Save Changes</span>
          </button>
          <button
            type="button"
            onClick={() => setResetOpen(true)}
            className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-card px-3.5 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Reset to Defaults</span>
          </button>
        </div>
      </header>

      {/* Tabs */}
      <div role="tablist" aria-label="Settings sections" className="flex flex-wrap gap-2 border-b border-border-muted pb-3">
        {(
          [
            ["filters", "Filters & Criteria"],
            ["boards", "Company Boards & Feeds"],
            ["providers", "AI & Provider Status"],
            ["smtp", "System & SMTP"],
          ] as [SettingsTab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={`rounded-xl border px-3.5 py-2 text-xs font-semibold transition-colors ${
              tab === key
                ? "border-accent-lime/50 bg-accent-lime/15 text-accent-lime"
                : "border-border-muted bg-bg-card text-text-secondary hover:text-text-primary"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "filters" && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="min-w-0 space-y-5 lg:col-span-7">
            <section aria-label="Title and location filters" className="neo-card min-w-0 space-y-4 overflow-hidden rounded-2xl p-5">
              <h2 className="text-base font-semibold text-text-heading">
                Title &amp; Location Filters
              </h2>

              <div>
                <div className="text-xs font-medium text-text-secondary">
                  Include Title Patterns
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {config.filters.include_titles.map((pat) => (
                    <span
                      key={pat}
                      className="inline-flex max-w-full min-w-0 items-start gap-1.5 rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1 text-xs text-text-primary"
                    >
                      <span className="min-w-0 flex-1 [overflow-wrap:anywhere] font-mono text-[11px] leading-relaxed">
                        {pat}
                      </span>
                      <button
                        type="button"
                        className="mt-0.5 shrink-0"
                        aria-label={`Remove include pattern ${pat}`}
                        onClick={() =>
                          setConfig({
                            ...config,
                            filters: {
                              ...config.filters,
                              include_titles: config.filters.include_titles.filter(
                                (p) => p !== pat
                              ),
                            },
                          })
                        }
                      >
                        <X className="h-3 w-3 text-text-muted hover:text-red-300" aria-hidden="true" />
                      </button>
                    </span>
                  ))}
                </div>
                <div className="mt-2 flex gap-2">
                  <input
                    aria-label="Add include title pattern"
                    value={newInclude}
                    onChange={(e) => setNewInclude(e.target.value)}
                    placeholder="Add include keyword or regex..."
                    className="flex-1 rounded-xl border border-border-muted bg-bg-base px-3 py-1.5 text-xs text-text-primary"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      if (!newInclude.trim()) return;
                      setConfig({
                        ...config,
                        filters: {
                          ...config.filters,
                          include_titles: [
                            ...config.filters.include_titles,
                            newInclude.trim(),
                          ],
                        },
                      });
                      setNewInclude("");
                    }}
                    className="btn-press rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-primary"
                  >
                    Add
                  </button>
                </div>
              </div>

              <div>
                <div className="text-xs font-medium text-text-secondary">
                  Exclude Title Patterns
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {config.filters.exclude_titles.map((pat) => (
                    <span
                      key={pat}
                      className="inline-flex max-w-full min-w-0 items-start gap-1.5 rounded-lg border border-border-muted bg-bg-base px-2.5 py-1 text-xs text-text-secondary"
                    >
                      <span className="min-w-0 flex-1 [overflow-wrap:anywhere] font-mono text-[11px] leading-relaxed">
                        {pat}
                      </span>
                      <button
                        type="button"
                        className="mt-0.5 shrink-0"
                        aria-label={`Remove exclude pattern ${pat}`}
                        onClick={() =>
                          setConfig({
                            ...config,
                            filters: {
                              ...config.filters,
                              exclude_titles: config.filters.exclude_titles.filter(
                                (p) => p !== pat
                              ),
                            },
                          })
                        }
                      >
                        <X className="h-3 w-3 text-text-muted hover:text-red-300" aria-hidden="true" />
                      </button>
                    </span>
                  ))}
                </div>
                <div className="mt-2 flex gap-2">
                  <input
                    aria-label="Add exclude title pattern"
                    value={newExclude}
                    onChange={(e) => setNewExclude(e.target.value)}
                    placeholder="Add exclude keyword (e.g. Principal)..."
                    className="flex-1 rounded-xl border border-border-muted bg-bg-base px-3 py-1.5 text-xs text-text-primary"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      if (!newExclude.trim()) return;
                      setConfig({
                        ...config,
                        filters: {
                          ...config.filters,
                          exclude_titles: [
                            ...config.filters.exclude_titles,
                            newExclude.trim(),
                          ],
                        },
                      });
                      setNewExclude("");
                    }}
                    className="btn-press rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-primary"
                  >
                    Add
                  </button>
                </div>
              </div>

              <div>
                <div className="text-xs font-medium text-text-secondary">
                  Target Locations
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {config.filters.locations.map((loc) => (
                    <span
                      key={loc}
                      className="inline-flex items-center gap-1 rounded-lg border border-accent-lime/35 bg-accent-lime/10 px-2.5 py-1 text-xs text-accent-lime"
                    >
                      <span>{loc}</span>
                      <button
                        type="button"
                        aria-label={`Remove location ${loc}`}
                        onClick={() =>
                          setConfig({
                            ...config,
                            filters: {
                              ...config.filters,
                              locations: config.filters.locations.filter((l) => l !== loc),
                            },
                          })
                        }
                      >
                        <X className="h-3 w-3" aria-hidden="true" />
                      </button>
                    </span>
                  ))}
                </div>
                <div className="mt-2 flex gap-2">
                  <input
                    aria-label="Add target location"
                    value={newLocation}
                    onChange={(e) => setNewLocation(e.target.value)}
                    placeholder="Add location (e.g. pune)..."
                    className="flex-1 rounded-xl border border-border-muted bg-bg-base px-3 py-1.5 text-xs text-text-primary"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      if (!newLocation.trim()) return;
                      setConfig({
                        ...config,
                        filters: {
                          ...config.filters,
                          locations: [...config.filters.locations, newLocation.trim()],
                        },
                      });
                      setNewLocation("");
                    }}
                    className="btn-press rounded-xl border border-border-muted bg-bg-elevated px-3 py-1.5 text-xs font-medium text-text-primary"
                  >
                    Add
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 pt-2 sm:grid-cols-2">
                <div className="flex items-center justify-between rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2.5">
                  <div>
                    <div className="text-xs font-semibold text-text-primary">Allow Remote Jobs</div>
                    <div className="text-[11px] text-text-muted">allow_remote</div>
                  </div>
                  <ToggleSwitch
                    checked={config.filters.allow_remote}
                    onChange={(v) =>
                      setConfig({ ...config, filters: { ...config.filters, allow_remote: v } })
                    }
                    label="Allow Remote Jobs"
                  />
                </div>

                <div className="flex items-center justify-between rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2.5">
                  <div>
                    <div className="text-xs font-semibold text-text-primary">Internship Only</div>
                    <div className="text-[11px] text-text-muted">internship_only</div>
                  </div>
                  <ToggleSwitch
                    checked={config.filters.internship_only}
                    onChange={(v) =>
                      setConfig({ ...config, filters: { ...config.filters, internship_only: v } })
                    }
                    label="Internship Only"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label htmlFor="cfg-stipend" className="block text-xs font-medium text-text-secondary">
                    Min Stipend (INR/mo)
                  </label>
                  <input
                    id="cfg-stipend"
                    type="number"
                    value={config.filters.min_stipend}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        filters: { ...config.filters, min_stipend: Number(e.target.value) },
                      })
                    }
                    className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm tabular-nums text-text-primary"
                  />
                </div>
                <div>
                  <label htmlFor="cfg-annual" className="block text-xs font-medium text-text-secondary">
                    Min Annual (INR/yr)
                  </label>
                  <input
                    id="cfg-annual"
                    type="number"
                    value={config.filters.min_annual}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        filters: { ...config.filters, min_annual: Number(e.target.value) },
                      })
                    }
                    className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm tabular-nums text-text-primary"
                  />
                </div>
                <div>
                  <label htmlFor="cfg-age" className="block text-xs font-medium text-text-secondary">
                    Max Age (days)
                  </label>
                  <input
                    id="cfg-age"
                    type="number"
                    value={config.filters.max_age_days}
                    onChange={(e) =>
                      setConfig({
                        ...config,
                        filters: { ...config.filters, max_age_days: Number(e.target.value) },
                      })
                    }
                    className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm tabular-nums text-text-primary"
                  />
                </div>
              </div>
            </section>

            <section aria-label="Score threshold" className="neo-card space-y-3 rounded-2xl p-5">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-text-heading">
                    Score &amp; Eligibility Threshold
                  </h2>
                  <p className="text-xs text-text-muted">
                    Minimum score for kit drafting &amp; digest (Near-misses: 5.0–5.9)
                  </p>
                </div>
                <span className="rounded-full bg-accent-lime px-3 py-1 text-xs font-bold tabular-nums text-bg-base">
                  {config.llm.score_threshold.toFixed(1)} · High Fit
                </span>
              </div>
              <input
                aria-label="Minimum Match Score Threshold"
                type="range"
                min={1}
                max={10}
                step={0.5}
                value={config.llm.score_threshold}
                onChange={(e) =>
                  setConfig({
                    ...config,
                    llm: { ...config.llm, score_threshold: Number(e.target.value) },
                  })
                }
                className="w-full accent-accent-lime"
              />
            </section>
          </div>

          <div className="space-y-5 lg:col-span-5">
            <section aria-label="Active company boards summary" className="neo-card space-y-3 rounded-2xl p-5">
              <h2 className="text-base font-semibold text-text-heading">
                Active Company Boards &amp; Feeds
              </h2>
              <p className="text-xs text-text-muted">
                7 ATS board types (145 boards in companies.yaml) + 3 public no-key feeds
              </p>

              <div className="space-y-2 text-xs">
                {[
                  ["Greenhouse", "87 boards"],
                  ["Ashby", "36 boards"],
                  ["Lever", "13 boards"],
                  ["SmartRecruiters", "7 boards"],
                  ["Recruitee", "1 board"],
                  ["Rippling", "1 board"],
                  ["Workable", "0 boards"],
                ].map(([name, count]) => (
                  <div
                    key={name}
                    className="flex items-center justify-between rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2"
                  >
                    <span className="font-medium text-text-primary">{name}</span>
                    <span className="rounded-full border border-accent-lime/40 bg-accent-lime/15 px-2.5 py-0.5 text-[11px] font-semibold tabular-nums text-accent-lime">
                      {count} · Active
                    </span>
                  </div>
                ))}
              </div>

              <button
                type="button"
                onClick={() => setTab("boards")}
                className="btn-press w-full rounded-xl border border-border-muted bg-bg-elevated py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
              >
                Manage Individual Boards &amp; Feeds →
              </button>
            </section>

            <section aria-label="AI and provider status" className="neo-card space-y-3 rounded-2xl p-5">
              <h2 className="text-base font-semibold text-text-heading">
                AI &amp; Provider Status
              </h2>
              <p className="text-xs text-text-muted">
                Verified connections with zero secret keys exposed to the browser
              </p>

              <div className="space-y-2.5 text-xs">
                <div className="flex items-center justify-between gap-2 rounded-xl border border-border-muted bg-bg-base/70 p-3">
                  <div>
                    <div className="font-semibold text-text-primary">
                      LLM Screening ({health.screen_model})
                    </div>
                    <div className="text-text-muted">
                      Key: {health.llm_configured ? "Configured (••••••)" : "Not set"}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      const r = await apiClient.testLLMConnection();
                      pushToast(r.message);
                    }}
                    className="btn-press shrink-0 whitespace-nowrap rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1.5 text-xs font-medium text-text-primary"
                  >
                    Test Connection
                  </button>
                </div>

                <div className="flex items-center justify-between gap-2 rounded-xl border border-border-muted bg-bg-base/70 p-3">
                  <div>
                    <div className="font-semibold text-text-primary">
                      SMTP Email Digest ({health.smtp_host}:{health.smtp_port})
                    </div>
                    <div className="text-text-muted">
                      Recipient: {health.mail_to} ·{" "}
                      {health.smtp_configured ? "Configured" : "Optional / Not Set"}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      const r = await apiClient.testSMTPConnection();
                      pushToast(r.message);
                    }}
                    className="btn-press shrink-0 whitespace-nowrap rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1.5 text-xs font-medium text-text-primary"
                  >
                    Send Test Email
                  </button>
                </div>
              </div>
            </section>
          </div>
        </div>
      )}

      {tab === "boards" && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <section className="neo-card space-y-4 rounded-2xl p-5 lg:col-span-5">
            <h2 className="text-base font-semibold text-text-heading">
              Public Feeds &amp; Extra ATS
            </h2>
            {(["remotive", "himalayas", "arbeitnow"] as const).map((feed) => (
              <div
                key={feed}
                className="flex items-center justify-between rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2.5"
              >
                <span className="text-xs font-semibold capitalize text-text-primary">
                  {feed} feed
                </span>
                <ToggleSwitch
                  checked={config.feeds[feed]}
                  onChange={(v) =>
                    setConfig({ ...config, feeds: { ...config.feeds, [feed]: v } })
                  }
                  label={`Toggle ${feed} feed`}
                />
              </div>
            ))}

            <form onSubmit={handleAddBoard} className="space-y-3 border-t border-border-muted pt-4">
              <h3 className="text-sm font-semibold text-text-heading">
                Add Custom ATS Board
              </h3>
              <select
                aria-label="ATS platform"
                value={boardAts}
                onChange={(e) => setBoardAts(e.target.value as CompanyBoard["ats"])}
                className="w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-xs text-text-primary"
              >
                <option value="greenhouse">Greenhouse</option>
                <option value="ashby">Ashby</option>
                <option value="lever">Lever</option>
                <option value="smartrecruiters">SmartRecruiters</option>
                <option value="workable">Workable</option>
                <option value="recruitee">Recruitee</option>
                <option value="rippling">Rippling</option>
              </select>
              <input
                aria-label="Company name"
                value={boardCompany}
                onChange={(e) => setBoardCompany(e.target.value)}
                placeholder="Company name (e.g. Stripe)"
                className="w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-xs text-text-primary"
              />
              <input
                aria-label="Board slug"
                value={boardSlug}
                onChange={(e) => setBoardSlug(e.target.value)}
                placeholder="Board slug (e.g. stripe)"
                className="w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-xs text-text-primary"
              />
              <button
                type="submit"
                className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base"
              >
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Add Board</span>
              </button>
            </form>
          </section>

          <section className="neo-card space-y-3 rounded-2xl p-5 lg:col-span-7">
            <h2 className="text-base font-semibold text-text-heading">
              Tracked Boards ({boards.length} sample shown)
            </h2>
            <div className="space-y-2">
              {boards.map((b) => (
                <div
                  key={`${b.ats}:${b.slug}`}
                  className="flex items-center justify-between rounded-xl border border-border-muted bg-bg-base/70 px-3.5 py-2.5 text-xs"
                >
                  <div>
                    <span className="font-semibold text-text-primary">{b.company}</span>
                    <span className="ml-2 text-text-muted">
                      {b.ats}:{b.slug}
                    </span>
                  </div>
                  <ToggleSwitch
                    checked={b.enabled}
                    onChange={(v) => apiClient.toggleCompanyBoard(b.slug, v)}
                    label={`Toggle ${b.company}`}
                  />
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {tab === "providers" && (
        <section className="neo-card max-w-2xl space-y-4 rounded-2xl p-5">
          <h2 className="text-base font-semibold text-text-heading">
            AI Provider &amp; Model Configuration
          </h2>
          <p className="text-xs text-text-muted">
            Secrets remain in <code className="text-accent-lime">.env</code> on the backend and are never returned to the browser.
          </p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
            <div className="rounded-xl border border-border-muted bg-bg-base/70 p-3">
              <div className="text-text-muted">Active Provider</div>
              <div className="mt-1 text-sm font-semibold uppercase text-text-primary">
                {health.llm_provider}
              </div>
            </div>
            <div className="rounded-xl border border-border-muted bg-bg-base/70 p-3">
              <div className="text-text-muted">Models (Screen / Draft)</div>
              <div className="mt-1 text-sm font-semibold text-text-primary">
                {health.screen_model} / {health.draft_model}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={async () => {
              const r = await apiClient.testLLMConnection();
              pushToast(r.message);
            }}
            className="btn-press rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base"
          >
            Test AI Connection
          </button>
          {health.ci_drift && health.ci_drift.unpushed_files.length > 0 && (
            <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs space-y-2">
              <div className="font-semibold text-amber-200">
                Local edits not live in CI yet: {health.ci_drift.unpushed_files.join(", ")}
              </div>
              <ul className="list-disc pl-4 space-y-1 text-text-secondary">
                {health.ci_drift.instructions.map((inst) => (
                  <li key={inst}>{inst}</li>
                ))}
              </ul>
              {health.ci_drift.profile_dirty && (
                <button
                  type="button"
                  onClick={async () => {
                    await apiClient.markProfileSyncedInCI();
                    pushToast("Marked PROFILE_JSON secret as synced", "success");
                  }}
                  className="btn-press rounded-lg border border-border-muted bg-bg-card px-3 py-1.5 text-[11px] font-semibold text-text-primary"
                >
                  Mark PROFILE_JSON Synced
                </button>
              )}
            </div>
          )}
        </section>
      )}

      {tab === "smtp" && (
        <section className="neo-card max-w-2xl space-y-4 rounded-2xl p-5">
          <h2 className="text-base font-semibold text-text-heading">
            Email Digest &amp; SMTP Status
          </h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
            <div className="rounded-xl border border-border-muted bg-bg-base/70 p-3">
              <div className="text-text-muted">SMTP Server</div>
              <div className="mt-1 text-sm font-semibold text-text-primary">
                {health.smtp_host}:{health.smtp_port}
              </div>
            </div>
            <div className="rounded-xl border border-border-muted bg-bg-base/70 p-3">
              <div className="text-text-muted">Recipient (MAIL_TO)</div>
              <div className="mt-1 text-sm font-semibold text-text-primary">
                {health.mail_to}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={async () => {
              const r = await apiClient.testSMTPConnection();
              pushToast(r.message);
            }}
            className="btn-press rounded-xl bg-accent-lime px-4 py-2 text-xs font-semibold text-bg-base"
          >
            Send Test Email
          </button>
        </section>
      )}

      <ConfirmDialog
        open={resetOpen}
        title="Reset Configuration to Defaults?"
        description="This reverts all filter patterns, pay floors, and thresholds back to the default sample config.yaml values."
        confirmLabel="Reset Defaults"
        onConfirm={handleResetConfirm}
        onCancel={() => setResetOpen(false)}
      />
    </div>
  );
}
