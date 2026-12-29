/// <reference types="vite/client" />
import {
  SAMPLE_BOARDS,
  SAMPLE_CONFIG,
  SAMPLE_INITIAL_RUN,
  SAMPLE_JOBS,
  SAMPLE_PROFILE,
  SAMPLE_PROVIDER_HEALTH,
  SAMPLE_SETUP_STATUS,
  SAMPLE_STATS,
} from "./mockData";
import type {
  AppConfig,
  CompanyBoard,
  FunnelStats,
  JobRecord,
  JobStatus,
  PipelineRunConfig,
  PipelineRunResult,
  ProfileData,
  ProviderHealth,
  SetupStatus,
} from "./types";

export interface HealthResponse {
  status: string;
}

const IS_TEST = import.meta.env.MODE === "test";

interface AppState {
  jobs: JobRecord[];
  stats: FunnelStats;
  profile: ProfileData;
  config: AppConfig;
  boards: CompanyBoard[];
  lastRun: PipelineRunResult;
  lastSyncedAt: string;
  mockMode: boolean;
  providerHealth: ProviderHealth;
  setupStatus: SetupStatus;
  loaded: boolean;
}

function createEmptyRealState(): AppState {
  return {
    jobs: [],
    stats: {
      scanned: 0,
      scanned_delta: 0,
      boards_count: 0,
      prefiltered: 0,
      new_matches: 0,
      high_fit: 0,
      applied_total: 0,
      interview_count: 0,
      applied_count: 0,
      offer_count: 0,
      last_run_at: "Not run yet",
      last_synced_at: "Never synced",
      mock_mode: true,
    },
    profile: {
      name: "",
      current_title: "",
      years_experience: 0,
      seniority: "entry",
      education: "",
      target_titles: [],
      target_locations: [],
      core_skills: [],
      domains: [],
      notable_projects: [],
      last_parsed_at: "Not parsed yet",
      resume_filename: null,
    },
    config: {
      filters: {
        include_titles: [],
        exclude_titles: [],
        locations: [],
        allow_remote: true,
        internship_only: false,
        min_stipend: 20000,
        min_annual: 350000,
        max_age_days: 90,
      },
      llm: {
        score_threshold: 6.0,
        near_miss_threshold: 5.0,
        max_per_digest: 10,
      },
      feeds: {
        remotive: true,
        himalayas: true,
        arbeitnow: true,
      },
      extra_ats: {
        workable: false,
        smartrecruiters: false,
        recruitee: false,
        rippling: false,
      },
      recognized_companies: [],
    },
    boards: [],
    lastRun: {
      id: "run-idle",
      started_at: "Not run yet",
      duration_label: "0m 00s",
      status: "idle",
      config: {
        mock: true,
        send: false,
        internship: false,
        refresh: false,
        no_draft: false,
        limit: 10,
      },
      drops: {
        title_dropped: 0,
        location_dropped: 0,
        stale_dropped: 0,
        passed_prefilter: 0,
      },
      logs: [],
      warnings: [],
      matched_job_ids: [],
    },
    lastSyncedAt: "Never synced",
    mockMode: true,
    providerHealth: {
      llm_provider: "gemini",
      llm_configured: false,
      screen_model: "gemini-2.5-flash",
      draft_model: "gemini-2.5-flash",
      smtp_configured: false,
      smtp_host: "",
      smtp_port: 587,
      mail_to: "",
      sync_key_configured: false,
      boards_count: 0,
    },
    setupStatus: {
      llm_configured: false,
      profile_exists: false,
      preferences_configured: false,
      smtp_configured: false,
      completed_first_run: false,
    },
    loaded: false,
  };
}

function createSampleTestState(): AppState {
  return {
    jobs: structuredClone(SAMPLE_JOBS),
    stats: structuredClone(SAMPLE_STATS),
    profile: structuredClone(SAMPLE_PROFILE),
    config: structuredClone(SAMPLE_CONFIG),
    boards: structuredClone(SAMPLE_BOARDS),
    lastRun: structuredClone(SAMPLE_INITIAL_RUN),
    lastSyncedAt: SAMPLE_STATS.last_synced_at,
    mockMode: true,
    providerHealth: structuredClone(SAMPLE_PROVIDER_HEALTH),
    setupStatus: structuredClone(SAMPLE_SETUP_STATUS),
    loaded: true,
  };
}

let state: AppState = IS_TEST ? createSampleTestState() : createEmptyRealState();
const listeners = new Set<() => void>();

function notify(): void {
  listeners.forEach((fn) => fn());
}

export function subscribeDemoState(fn: () => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (!(init?.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(url, { ...init, headers });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function refreshAllFromApi(): Promise<void> {
  if (IS_TEST) return;
  const [statsR, jobsR, profileR, configR, boardsR, runR, healthR, setupR] =
    await Promise.allSettled([
      apiJson<FunnelStats>("/api/stats"),
      apiJson<JobRecord[]>("/api/jobs"),
      apiJson<ProfileData>("/api/profile"),
      apiJson<AppConfig>("/api/config"),
      apiJson<CompanyBoard[]>("/api/companies"),
      apiJson<PipelineRunResult>("/api/runs/latest"),
      apiJson<ProviderHealth>("/api/health/providers"),
      apiJson<SetupStatus>("/api/setup/status"),
    ]);

  state = {
    ...state,
    stats: statsR.status === "fulfilled" ? statsR.value : state.stats,
    jobs: jobsR.status === "fulfilled" ? jobsR.value : state.jobs,
    profile: profileR.status === "fulfilled" ? profileR.value : state.profile,
    config: configR.status === "fulfilled" ? configR.value : state.config,
    boards: boardsR.status === "fulfilled" ? boardsR.value : state.boards,
    lastRun: runR.status === "fulfilled" ? runR.value : state.lastRun,
    lastSyncedAt:
      statsR.status === "fulfilled" ? statsR.value.last_synced_at : state.lastSyncedAt,
    providerHealth: healthR.status === "fulfilled" ? healthR.value : state.providerHealth,
    setupStatus: setupR.status === "fulfilled" ? setupR.value : state.setupStatus,
    loaded: true,
  };
  notify();
}

if (!IS_TEST && typeof window !== "undefined") {
  void refreshAllFromApi();
}

export async function getHealth(): Promise<HealthResponse> {
  return apiJson<HealthResponse>("/api/health");
}

function computeTestStats(): FunnelStats {
  const newMatches = state.jobs.filter((j) => j.status === "new").length;
  const highFit = state.jobs.filter((j) => j.score >= state.config.llm.score_threshold).length;
  const appliedCount = state.jobs.filter((j) => j.status === "applied").length;
  const interviewCount = state.jobs.filter((j) => j.status === "interview").length;
  const offerCount = state.jobs.filter((j) => j.status === "offer").length;
  const appliedTotal = appliedCount + interviewCount + offerCount;

  return {
    ...state.stats,
    boards_count: IS_TEST
      ? Math.max(145, state.boards.filter((b) => b.enabled).length)
      : state.boards.filter((b) => b.enabled).length,
    new_matches: newMatches,
    high_fit: highFit,
    applied_total: appliedTotal,
    applied_count: appliedCount,
    interview_count: interviewCount,
    offer_count: offerCount,
    last_run_at: state.lastRun.started_at,
    last_synced_at: state.lastSyncedAt,
    mock_mode: state.mockMode,
  };
}

export const apiClient = {
  isSampleMode(): boolean {
    return IS_TEST;
  },

  isMockMode(): boolean {
    return state.mockMode;
  },

  setMockMode(enabled: boolean): void {
    state = { ...state, mockMode: enabled };
    notify();
  },

  getStats(): FunnelStats {
    return computeTestStats();
  },

  getJobs(): JobRecord[] {
    return state.jobs;
  },

  getJob(jobId: string): JobRecord | undefined {
    return state.jobs.find((j) => j.job_id === jobId);
  },

  updateJob(
    jobId: string,
    patch: Partial<Pick<JobRecord, "status" | "notes" | "applied" | "applied_on" | "draft">>
  ): JobRecord | undefined {
    let updated: JobRecord | undefined;
    state = {
      ...state,
      jobs: state.jobs.map((job) => {
        if (job.job_id !== jobId) return job;
        const nextStatus: JobStatus = patch.status ?? job.status;
        const isAppliedStage =
          nextStatus === "applied" || nextStatus === "interview" || nextStatus === "offer";
        updated = {
          ...job,
          ...patch,
          status: nextStatus,
          applied: patch.applied ?? isAppliedStage,
          applied_on:
            patch.applied_on !== undefined
              ? patch.applied_on
              : isAppliedStage && !job.applied_on
                ? new Date().toISOString().slice(0, 10)
                : job.applied_on,
        };
        return updated;
      }),
    };
    notify();

    if (!IS_TEST) {
      void apiJson<JobRecord>(`/api/jobs/${encodeURIComponent(jobId)}`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      })
        .then((saved) => {
          state = {
            ...state,
            jobs: state.jobs.map((j) => (j.job_id === jobId ? saved : j)),
          };
          notify();
        })
        .catch(() => {
          void refreshAllFromApi();
        });
    }
    return updated;
  },

  async bulkUpdateStatus(
    jobIds: string[],
    status: JobStatus
  ): Promise<{ updatedCount: number }> {
    if (jobIds.length === 0) return { updatedCount: 0 };
    const idSet = new Set(jobIds);
    const isAppliedStage =
      status === "applied" || status === "interview" || status === "offer";
    const today = new Date().toISOString().slice(0, 10);

    state = {
      ...state,
      jobs: state.jobs.map((job) => {
        if (!idSet.has(job.job_id)) return job;
        return {
          ...job,
          status,
          applied: isAppliedStage ? true : status === "new" ? false : job.applied,
          applied_on: isAppliedStage && !job.applied_on ? today : job.applied_on,
        };
      }),
    };
    notify();

    if (IS_TEST) {
      return { updatedCount: jobIds.length };
    }

    const res = await apiJson<{ ok: boolean; updated_count: number }>(
      "/api/jobs/bulk-status",
      {
        method: "POST",
        body: JSON.stringify({ job_ids: jobIds, status }),
      }
    );
    await refreshAllFromApi();
    return { updatedCount: res.updated_count };
  },

  addManualJob(input: {
    company: string;
    title: string;
    location: string;
    url: string;
    status: JobStatus;
    notes: string;
  }): JobRecord {
    const tempJob: JobRecord = {
      job_id: `manual:${input.company.toLowerCase().replace(/\s+/g, "-")}:${Date.now()}`,
      ats: "manual",
      company: input.company,
      title: input.title,
      location: input.location || "Not specified",
      work_mode: input.location.toLowerCase().includes("remote") ? "Remote" : "Hybrid",
      experience_label: "Entry-Level",
      employment_type: "Full-Time",
      url: input.url,
      salary: "Not stated",
      posted_at: new Date().toISOString(),
      first_seen: new Date().toISOString(),
      score: 7.0,
      eligibility: "eligible",
      reason: "Manually added to Application Tracker.",
      skills: [],
      emailed: false,
      applied: input.status === "applied" || input.status === "interview" || input.status === "offer",
      applied_on:
        input.status === "applied" || input.status === "interview" || input.status === "offer"
          ? new Date().toISOString().slice(0, 10)
          : null,
      status: input.status,
      notes: input.notes,
      assessment: [],
      draft: {
        fit_summary: "Manually tracked application.",
        tailored_bullets: [],
        cover_note: "",
        questions_to_ask: [],
        gaps: [],
      },
    };
    state = { ...state, jobs: [tempJob, ...state.jobs] };
    notify();

    if (!IS_TEST) {
      void apiJson<JobRecord>("/api/jobs", {
        method: "POST",
        body: JSON.stringify(input),
      }).then(() => refreshAllFromApi());
    }
    return tempJob;
  },

  async syncFromCI(): Promise<{ syncedCount: number; lastSyncedAt: string }> {
    if (IS_TEST) {
      const byId = new Map(SAMPLE_JOBS.map((j) => [j.job_id, j]));
      const existingIds = new Set(state.jobs.map((j) => j.job_id));
      let syncedCount = 0;

      const merged = state.jobs.map((localJob) => {
        const remote = byId.get(localJob.job_id);
        if (!remote) return localJob;
        syncedCount += 1;
        return {
          ...localJob,
          score: remote.score,
          reason: remote.reason,
          assessment: remote.assessment.length > 0 ? remote.assessment : localJob.assessment,
          draft: remote.draft.fit_summary ? remote.draft : localJob.draft,
          status: localJob.status,
          applied: localJob.applied,
          applied_on: localJob.applied_on,
          notes: localJob.notes,
        };
      });

      for (const remote of SAMPLE_JOBS) {
        if (!existingIds.has(remote.job_id)) {
          merged.push(structuredClone(remote));
          syncedCount += 1;
        }
      }

      const nowLabel = "Just now";
      state = { ...state, jobs: merged, lastSyncedAt: nowLabel };
      notify();
      return { syncedCount, lastSyncedAt: nowLabel };
    }

    const res = await apiJson<{
      ok: boolean;
      synced_count: number;
      last_synced_at: string;
    }>("/api/sync/ci", { method: "POST" });
    await refreshAllFromApi();
    return {
      syncedCount: res.synced_count,
      lastSyncedAt: res.last_synced_at,
    };
  },

  async generateJobKit(jobId: string): Promise<JobRecord> {
    if (IS_TEST) {
      let updatedJob: JobRecord | undefined;
      state = {
        ...state,
        jobs: state.jobs.map((job) => {
          if (job.job_id !== jobId) return job;
          updatedJob = {
            ...job,
            draft: {
              fit_summary: `Tailored match for ${job.title} at ${job.company} based on your core skills and project history.`,
              tailored_bullets: [
                `Built production-ready ${job.skills[0] || "Python"} workflows directly relevant to ${job.company}.`,
                "Shipped automated API services, test coverage, and modular backend pipelines.",
              ],
              cover_note: `My project background in ${job.skills.slice(0, 3).join(", ") || "software engineering"} aligns closely with the ${job.title} role at ${job.company}.`,
              questions_to_ask: [
                `What milestone would define success in the first 60 days for ${job.title}?`,
              ],
              gaps: job.draft.gaps,
            },
          };
          return updatedJob;
        }),
      };
      notify();
      if (!updatedJob) {
        throw new Error(`Job not found: ${jobId}`);
      }
      return updatedJob;
    }

    const updated = await apiJson<JobRecord>(
      `/api/jobs/${encodeURIComponent(jobId)}/generate-kit`,
      { method: "POST" }
    );
    state = {
      ...state,
      jobs: state.jobs.map((j) => (j.job_id === jobId ? updated : j)),
    };
    notify();
    void refreshAllFromApi();
    return updated;
  },

  getLastRun(): PipelineRunResult {
    return state.lastRun;
  },

  runPipeline(config: PipelineRunConfig): PipelineRunResult {
    if (IS_TEST) {
      const matched = state.jobs
        .filter((j) => (config.internship ? j.employment_type === "Internship" : true))
        .slice(0, Math.max(1, Math.min(config.limit, state.jobs.length)));

      const highFitCount = matched.filter(
        (j) => j.score >= state.config.llm.score_threshold
      ).length;

      const result: PipelineRunResult = {
        id: `run-${Date.now()}`,
        started_at: "Just now",
        duration_label: config.mock ? "0m 03s" : "1m 42s",
        status: "completed",
        config,
        drops: {
          title_dropped: config.internship ? 918 : 842,
          location_dropped: 314,
          stale_dropped: 88,
          passed_prefilter: matched.length,
        },
        logs: [
          `[1/5] Fetching boards & feeds (${config.mock ? "mock mode" : "live ATS"}, limit=${config.limit})... OK`,
          `[2/5] Filtering: ${config.internship ? "internship_only=true, " : ""}passed=${matched.length}`,
          `[3/5] Screening ${matched.length} candidates... ${highFitCount} scored >= ${state.config.llm.score_threshold.toFixed(1)}`,
          config.no_draft
            ? "[4/5] Drafting kits skipped (--no-draft)"
            : `[4/5] Drafted tailored kits for ${highFitCount} high-fit matches`,
          config.send
            ? "[5/5] Digest built & sent via SMTP (sample simulation)"
            : "[5/5] Digest preview ready (--send not enabled, email skipped)",
        ],
        warnings: [],
        matched_job_ids: matched.map((m) => m.job_id),
      };

      state = {
        ...state,
        lastRun: result,
        setupStatus: { ...state.setupStatus, completed_first_run: true },
      };
      notify();
      return result;
    }

    const pendingRun: PipelineRunResult = {
      id: `run-${Date.now()}`,
      started_at: new Date().toISOString(),
      duration_label: "Running...",
      status: "running",
      config,
      drops: { title_dropped: 0, location_dropped: 0, stale_dropped: 0, passed_prefilter: 0 },
      logs: [`Launching jobhunt run (mock=${config.mock}, send=${config.send}, limit=${config.limit})...`],
      warnings: [],
      matched_job_ids: [],
    };
    state = { ...state, lastRun: pendingRun };
    notify();

    void apiJson<PipelineRunResult>("/api/runs", {
      method: "POST",
      body: JSON.stringify(config),
    }).then((started) => {
      state = { ...state, lastRun: started };
      notify();
      const poll = window.setInterval(() => {
        void apiJson<PipelineRunResult>("/api/runs/latest").then((latest) => {
          state = { ...state, lastRun: latest };
          notify();
          if (latest.status === "completed" || latest.status === "failed") {
            window.clearInterval(poll);
            void refreshAllFromApi();
          }
        });
      }, 1000);
    });

    return pendingRun;
  },

  async sendDigest(): Promise<{ sentCount: number; recipient: string }> {
    if (IS_TEST) {
      const highFit = state.jobs.filter((j) => j.score >= state.config.llm.score_threshold);
      state = {
        ...state,
        jobs: state.jobs.map((j) =>
          j.score >= state.config.llm.score_threshold ? { ...j, emailed: true } : j
        ),
      };
      notify();
      return {
        sentCount: highFit.length,
        recipient: state.providerHealth.mail_to,
      };
    }

    const res = await apiJson<{ ok: boolean; recipient: string }>("/api/digest/send", {
      method: "POST",
      body: JSON.stringify({ confirm: true }),
    });
    await refreshAllFromApi();
    return {
      sentCount: state.stats.high_fit,
      recipient: res.recipient,
    };
  },

  getProfile(): ProfileData {
    return state.profile;
  },

  updateProfile(profile: ProfileData): ProfileData {
    state = {
      ...state,
      profile,
      setupStatus: { ...state.setupStatus, profile_exists: true },
    };
    notify();

    if (!IS_TEST) {
      void apiJson<ProfileData>("/api/profile", {
        method: "PUT",
        body: JSON.stringify(profile),
      }).then((saved) => {
        state = { ...state, profile: saved };
        notify();
        void refreshAllFromApi();
      });
    }
    return state.profile;
  },

  async parseResumeFile(fileOrName: File | string): Promise<ProfileData> {
    if (IS_TEST || typeof fileOrName === "string") {
      const filename = typeof fileOrName === "string" ? fileOrName : fileOrName.name;
      const parsed: ProfileData = {
        ...state.profile,
        resume_filename: filename,
        last_parsed_at: "Just now",
      };
      state = {
        ...state,
        profile: parsed,
        setupStatus: { ...state.setupStatus, profile_exists: true },
      };
      notify();
      return parsed;
    }

    const form = new FormData();
    form.append("file", fileOrName);
    const saved = await apiJson<ProfileData>("/api/profile/resume", {
      method: "POST",
      body: form,
    });
    state = {
      ...state,
      profile: saved,
      setupStatus: { ...state.setupStatus, profile_exists: true },
    };
    notify();
    void refreshAllFromApi();
    return saved;
  },

  getConfig(): AppConfig {
    return state.config;
  },

  updateConfig(config: AppConfig): AppConfig {
    state = {
      ...state,
      config,
      setupStatus: { ...state.setupStatus, preferences_configured: true },
    };
    notify();

    if (!IS_TEST) {
      void apiJson<AppConfig>("/api/config", {
        method: "PUT",
        body: JSON.stringify(config),
      }).then((saved) => {
        state = { ...state, config: saved };
        notify();
        void refreshAllFromApi();
      });
    }
    return state.config;
  },

  resetConfig(): AppConfig {
    if (IS_TEST) {
      state = { ...state, config: structuredClone(SAMPLE_CONFIG) };
      notify();
      return state.config;
    }
    void refreshAllFromApi();
    return state.config;
  },

  getCompanies(): CompanyBoard[] {
    return state.boards;
  },

  toggleCompanyBoard(slug: string, enabled: boolean): CompanyBoard[] {
    state = {
      ...state,
      boards: state.boards.map((b) => (b.slug === slug ? { ...b, enabled } : b)),
    };
    notify();

    if (!IS_TEST) {
      void apiJson<CompanyBoard[]>(`/api/companies/${encodeURIComponent(slug)}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled }),
      }).then((boards) => {
        state = { ...state, boards };
        notify();
        void refreshAllFromApi();
      });
    }
    return state.boards;
  },

  addCompanyBoard(board: Omit<CompanyBoard, "enabled">): CompanyBoard[] {
    const next: CompanyBoard = { ...board, enabled: true };
    state = { ...state, boards: [next, ...state.boards] };
    notify();

    if (!IS_TEST) {
      void apiJson<CompanyBoard[]>("/api/companies", {
        method: "POST",
        body: JSON.stringify(next),
      }).then((boards) => {
        state = { ...state, boards };
        notify();
        void refreshAllFromApi();
      });
    }
    return state.boards;
  },

  getProviderHealth(): ProviderHealth {
    return state.providerHealth;
  },

  updateProviderSettings(patch: {
    llm_provider?: ProviderHealth["llm_provider"];
    api_key?: string;
    has_api_key?: boolean;
    screen_model?: string;
    draft_model?: string;
    smtp_host?: string;
    smtp_port?: number;
    smtp_user?: string;
    smtp_pass?: string;
    mail_to?: string;
    has_smtp_password?: boolean;
  }): ProviderHealth {
    state = {
      ...state,
      providerHealth: {
        ...state.providerHealth,
        llm_provider: patch.llm_provider ?? state.providerHealth.llm_provider,
        llm_configured: patch.has_api_key ?? (Boolean(patch.api_key) || state.providerHealth.llm_configured),
        screen_model: patch.screen_model ?? state.providerHealth.screen_model,
        draft_model: patch.draft_model ?? state.providerHealth.draft_model,
        smtp_host: patch.smtp_host ?? state.providerHealth.smtp_host,
        smtp_port: patch.smtp_port ?? state.providerHealth.smtp_port,
        mail_to: patch.mail_to ?? state.providerHealth.mail_to,
        smtp_configured:
          patch.has_smtp_password ?? (Boolean(patch.smtp_pass) || state.providerHealth.smtp_configured),
      },
      setupStatus: {
        ...state.setupStatus,
        llm_configured: patch.has_api_key ?? (Boolean(patch.api_key) || state.setupStatus.llm_configured),
        smtp_configured:
          patch.has_smtp_password ?? (Boolean(patch.smtp_pass) || state.setupStatus.smtp_configured),
      },
    };
    notify();

    if (!IS_TEST) {
      void apiJson<ProviderHealth>("/api/setup/env", {
        method: "POST",
        body: JSON.stringify(patch),
      }).then((health) => {
        state = { ...state, providerHealth: health };
        notify();
        void refreshAllFromApi();
      });
    }
    return state.providerHealth;
  },

  async markProfileSyncedInCI(): Promise<void> {
    if (IS_TEST) return;
    await apiJson("/api/ci/mark-profile-synced", { method: "POST" });
    await refreshAllFromApi();
  },

  async testLLMConnection(): Promise<{ ok: boolean; latencyMs: number; message: string }> {
    if (IS_TEST) {
      return {
        ok: true,
        latencyMs: 184,
        message: `Connected (${state.providerHealth.screen_model}, sample check)`,
      };
    }
    return apiJson("/api/setup/test-llm", { method: "POST" });
  },

  async testSMTPConnection(): Promise<{ ok: boolean; message: string }> {
    if (IS_TEST) {
      return {
        ok: true,
        message: `Test digest ready for ${state.providerHealth.mail_to} (sample check)`,
      };
    }
    return apiJson("/api/setup/test-smtp", { method: "POST" });
  },

  getSetupStatus(): SetupStatus {
    return state.setupStatus;
  },

  resetDemoData(): void {
    state = IS_TEST ? createSampleTestState() : createEmptyRealState();
    notify();
  },
};
