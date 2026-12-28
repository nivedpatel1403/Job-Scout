export type JobStatus =
  | "new"
  | "saved"
  | "applied"
  | "interview"
  | "offer"
  | "rejected"
  | "skipped";

export type EligibilityStatus = "eligible" | "uncertain" | "ineligible";
export type RequirementStatus = "met" | "partial" | "missing" | "unknown";
export type AtsSource =
  | "greenhouse"
  | "lever"
  | "ashby"
  | "workable"
  | "smartrecruiters"
  | "recruitee"
  | "rippling"
  | "remotive"
  | "himalayas"
  | "arbeitnow"
  | "manual";

export interface RequirementEvidence {
  requirement: string;
  status: RequirementStatus;
  evidence: string;
  quoted_jd: string;
}

export interface ApplicationKit {
  fit_summary: string;
  tailored_bullets: string[];
  cover_note: string;
  questions_to_ask: string[];
  gaps: string[];
}

export interface JobRecord {
  job_id: string;
  ats: AtsSource;
  company: string;
  title: string;
  location: string;
  work_mode: "Remote" | "Hybrid" | "On-site";
  experience_label: string;
  employment_type: "Internship" | "Full-Time" | "Apprenticeship" | "Part-Time";
  url: string;
  salary: string;
  posted_at: string;
  first_seen: string;
  score: number;
  eligibility: EligibilityStatus;
  reason: string;
  skills: string[];
  emailed: boolean;
  applied: boolean;
  applied_on: string | null;
  status: JobStatus;
  notes: string;
  assessment: RequirementEvidence[];
  draft: ApplicationKit;
}

export interface FunnelStats {
  scanned: number;
  scanned_delta: number;
  boards_count: number;
  prefiltered: number;
  new_matches: number;
  high_fit: number;
  applied_total: number;
  interview_count: number;
  applied_count: number;
  offer_count: number;
  last_run_at: string;
  last_synced_at: string;
  mock_mode: boolean;
}

export interface PipelineRunConfig {
  mock: boolean;
  send: boolean;
  internship: boolean;
  refresh: boolean;
  no_draft: boolean;
  limit: number;
}

export interface PipelineRunResult {
  id: string;
  started_at: string;
  duration_label: string;
  status: "idle" | "running" | "completed" | "failed";
  config: PipelineRunConfig;
  drops: {
    title_dropped: number;
    location_dropped: number;
    stale_dropped: number;
    passed_prefilter: number;
  };
  logs: string[];
  warnings: string[];
  matched_job_ids: string[];
}

export interface ProfileData {
  name: string;
  current_title: string;
  years_experience: number;
  seniority: "intern" | "entry" | "junior" | "mid";
  education: string;
  target_titles: string[];
  target_locations: string[];
  core_skills: string[];
  domains: string[];
  notable_projects: string[];
  last_parsed_at: string;
  resume_filename: string | null;
}

export interface AppConfig {
  filters: {
    include_titles: string[];
    exclude_titles: string[];
    locations: string[];
    allow_remote: boolean;
    internship_only: boolean;
    min_stipend: number;
    min_annual: number;
    max_age_days: number;
  };
  llm: {
    score_threshold: number;
    near_miss_threshold: number;
    max_per_digest: number;
  };
  feeds: {
    remotive: boolean;
    himalayas: boolean;
    arbeitnow: boolean;
  };
  extra_ats: {
    workable: boolean;
    smartrecruiters: boolean;
    recruitee: boolean;
    rippling: boolean;
  };
  recognized_companies: string[];
}

export interface CompanyBoard {
  ats: Exclude<AtsSource, "remotive" | "himalayas" | "arbeitnow" | "manual">;
  slug: string;
  company: string;
  enabled: boolean;
}

export interface CiDriftStatus {
  config_dirty: boolean;
  companies_dirty: boolean;
  profile_dirty: boolean;
  unpushed_files: string[];
  instructions: string[];
}

export interface ProviderHealth {
  llm_provider: "gemini" | "anthropic" | "groq" | "openai-compatible" | "ollama";
  llm_configured: boolean;
  screen_model: string;
  draft_model: string;
  smtp_configured: boolean;
  smtp_host: string;
  smtp_port: number;
  mail_to: string;
  sync_key_configured?: boolean;
  boards_count: number;
  ci_drift?: CiDriftStatus;
}

export interface SetupStatus {
  llm_configured: boolean;
  profile_exists: boolean;
  preferences_configured: boolean;
  smtp_configured: boolean;
  completed_first_run: boolean;
}
