import { useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Eye,
  EyeOff,
  Mail,
  Play,
  Plus,
  Upload,
} from "lucide-react";
import { apiClient } from "../api/client";
import type { ProviderHealth } from "../api/types";
import { SetupWizardShell } from "../components/SetupWizardShell";
import { ToggleSwitch } from "../components/ToggleSwitch";
import { useToast } from "../components/ToastContext";

const PROVIDERS: {
  id: ProviderHealth["llm_provider"];
  label: string;
  screen: string;
  draft: string;
}[] = [
  {
    id: "gemini",
    label: "Gemini",
    screen: "gemini-3.5-flash-lite",
    draft: "gemini-3.6-flash",
  },
  {
    id: "anthropic",
    label: "Anthropic",
    screen: "claude-haiku-4-5-20251001",
    draft: "claude-sonnet-5",
  },
  {
    id: "groq",
    label: "Groq",
    screen: "llama-3.3-70b-versatile",
    draft: "llama-3.3-70b-versatile",
  },
  {
    id: "openai-compatible",
    label: "OpenAI-compatible",
    screen: "gpt-4o-mini",
    draft: "gpt-4o",
  },
  {
    id: "ollama",
    label: "Ollama (Local)",
    screen: "llama3.1",
    draft: "llama3.1",
  },
];

function parseStep(raw: string | null): 1 | 2 | 3 | 4 | 5 {
  const n = Number(raw);
  if (n >= 1 && n <= 5) return n as 1 | 2 | 3 | 4 | 5;
  return 1;
}

export function SetupPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { pushToast } = useToast();
  const step = parseStep(searchParams.get("step"));

  const health = apiClient.getProviderHealth();
  const initialProfile = apiClient.getProfile();
  const initialConfig = apiClient.getConfig();

  // Step 1 state — API key is volatile memory only (never stored in localStorage)
  const [provider, setProvider] = useState<ProviderHealth["llm_provider"]>(health.llm_provider);
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [screenModel, setScreenModel] = useState(health.screen_model);
  const [draftModel, setDraftModel] = useState(health.draft_model);
  const [llmStatusMsg, setLlmStatusMsg] = useState<string | null>(
    health.llm_configured ? "Connected · Sample check ready" : null
  );

  // Step 2 state
  const [profile, setProfile] = useState(() => structuredClone(initialProfile));
  const fileRef = useRef<HTMLInputElement>(null);

  // Step 3 state
  const [locations, setLocations] = useState<string[]>(initialConfig.filters.locations);
  const [newLoc, setNewLoc] = useState("");
  const [allowInternships, setAllowInternships] = useState(true);
  const [allowFullTime, setAllowFullTime] = useState(!initialConfig.filters.internship_only);
  const [minAnnual, setMinAnnual] = useState(initialConfig.filters.min_annual);
  const [minStipend, setMinStipend] = useState(initialConfig.filters.min_stipend);
  const [scoreThreshold, setScoreThreshold] = useState(initialConfig.llm.score_threshold);

  // Step 4 state — SMTP password is volatile memory only (never stored in localStorage)
  const [smtpEnabled, setSmtpEnabled] = useState(health.smtp_configured);
  const [smtpHost, setSmtpHost] = useState(health.smtp_host);
  const [smtpPort, setSmtpPort] = useState(health.smtp_port);
  const [smtpUser, setSmtpUser] = useState(health.mail_to);
  const [smtpPass, setSmtpPass] = useState("");
  const [mailTo, setMailTo] = useState(health.mail_to);
  const [smtpStatusMsg, setSmtpStatusMsg] = useState<string | null>(null);

  // Step 5 state
  const [runLogs, setRunLogs] = useState<string[]>(apiClient.getLastRun().logs);
  const [firstRunDone, setFirstRunDone] = useState(false);

  function goToStep(next: 1 | 2 | 3 | 4 | 5) {
    setSearchParams({ step: String(next) }, { replace: true });
  }

  function handleSelectProvider(id: ProviderHealth["llm_provider"]) {
    setProvider(id);
    const preset = PROVIDERS.find((p) => p.id === id);
    if (preset) {
      setScreenModel(preset.screen);
      setDraftModel(preset.draft);
    }
  }

  async function handleTestLLM() {
    apiClient.updateProviderSettings({
      llm_provider: provider,
      api_key: apiKeyInput.trim() || undefined,
      has_api_key: apiKeyInput.trim().length > 0 || provider === "ollama" || health.llm_configured,
      screen_model: screenModel,
      draft_model: draftModel,
    });
    const res = await apiClient.testLLMConnection();
    setLlmStatusMsg(`Connected · ${res.latencyMs}ms (${screenModel})`);
    pushToast(res.message);
  }

  function handleSaveStep1() {
    apiClient.updateProviderSettings({
      llm_provider: provider,
      api_key: apiKeyInput.trim() || undefined,
      has_api_key: apiKeyInput.trim().length > 0 || provider === "ollama" || health.llm_configured,
      screen_model: screenModel,
      draft_model: draftModel,
    });
    goToStep(2);
  }

  async function handleResumeSelected(file: File | undefined) {
    if (!file) return;
    try {
      const updated = await apiClient.parseResumeFile(file);
      setProfile(structuredClone(updated));
      pushToast(`Parsed ${file.name}`, "success");
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Resume parse failed", "error");
    }
  }

  function handleSaveStep3() {
    const cfg = apiClient.getConfig();
    apiClient.updateConfig({
      ...cfg,
      filters: {
        ...cfg.filters,
        locations,
        internship_only: allowInternships && !allowFullTime,
        min_annual: minAnnual,
        min_stipend: minStipend,
      },
      llm: {
        ...cfg.llm,
        score_threshold: scoreThreshold,
      },
    });
    goToStep(4);
  }

  async function handleTestSMTP() {
    apiClient.updateProviderSettings({
      smtp_host: smtpHost,
      smtp_port: smtpPort,
      smtp_pass: smtpPass.trim() || undefined,
      mail_to: mailTo,
      has_smtp_password: smtpPass.trim().length > 0 || smtpEnabled,
    });
    const res = await apiClient.testSMTPConnection();
    setSmtpStatusMsg(res.message);
    pushToast(res.message);
  }

  function handleSaveStep4(skip: boolean) {
    apiClient.updateProviderSettings({
      smtp_host: smtpHost,
      smtp_port: smtpPort,
      smtp_pass: smtpPass.trim() || undefined,
      mail_to: mailTo,
      has_smtp_password: !skip && (smtpEnabled || smtpPass.trim().length > 0),
    });
    goToStep(5);
  }

  function handleTriggerFirstRun(mockMode: boolean) {
    const run = apiClient.runPipeline({
      mock: mockMode,
      send: false,
      internship: allowInternships && !allowFullTime,
      refresh: false,
      no_draft: false,
      limit: mockMode ? 25 : 5,
    });
    setRunLogs(run.logs);
    setFirstRunDone(true);
    pushToast(
      `First ${mockMode ? "smoke" : "live"} run complete: ${run.matched_job_ids.length} matches`
    );
  }

  return (
    <SetupWizardShell currentStep={step} onSelectStep={goToStep}>
      {step === 1 && (
        <div className="space-y-6">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
              Step 1 of 5
            </p>
            <h1 className="mt-1 text-2xl font-bold text-text-primary">
              Configure AI Provider
            </h1>
            <p className="mt-1 text-sm text-text-muted">
              Select your LLM backend for requirement screening and application kit drafting. Keys stay in{" "}
              <code className="text-accent-lime">.env</code> only (never stored in browser localStorage).
            </p>
          </div>

          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-text-muted">
              Select Provider
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2.5 sm:grid-cols-5">
              {PROVIDERS.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => handleSelectProvider(p.id)}
                  className={`btn-press rounded-xl border px-3 py-2.5 text-xs font-semibold transition-colors ${
                    provider === p.id
                      ? "border-accent-lime bg-accent-lime/15 text-accent-lime"
                      : "border-border-muted bg-bg-elevated text-text-secondary hover:text-text-primary"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          {provider !== "ollama" && (
            <div>
              <label htmlFor="setup-api-key" className="block text-xs font-medium text-text-secondary">
                API Key (stored in .env on backend; not persisted in localStorage)
              </label>
              <div className="relative mt-1.5">
                <input
                  id="setup-api-key"
                  type={showKey ? "text" : "password"}
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder="Paste API key or skip to use Mock Mode..."
                  className="w-full rounded-xl border border-border-muted bg-bg-base py-2.5 pr-10 pl-3.5 text-sm text-text-primary placeholder:text-text-muted"
                />
                <button
                  type="button"
                  onClick={() => setShowKey((s) => !s)}
                  aria-label={showKey ? "Hide API key" : "Show API key"}
                  className="absolute top-1/2 right-2.5 -translate-y-1/2 rounded p-1 text-text-muted hover:text-text-primary"
                >
                  {showKey ? (
                    <EyeOff className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <Eye className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="setup-screen-model" className="block text-xs font-medium text-text-secondary">
                Screening Model
              </label>
              <input
                id="setup-screen-model"
                value={screenModel}
                onChange={(e) => setScreenModel(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-border-muted bg-bg-base px-3.5 py-2 text-sm text-text-primary"
              />
            </div>
            <div>
              <label htmlFor="setup-draft-model" className="block text-xs font-medium text-text-secondary">
                Drafting Model
              </label>
              <input
                id="setup-draft-model"
                value={draftModel}
                onChange={(e) => setDraftModel(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-border-muted bg-bg-base px-3.5 py-2 text-sm text-text-primary"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={handleTestLLM}
              className="btn-press rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-semibold text-text-primary hover:border-accent-lime/50"
            >
              Test Connection
            </button>
            {llmStatusMsg && (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-status-green/60 bg-status-green/20 px-3 py-1 text-xs font-medium text-emerald-300">
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{llmStatusMsg}</span>
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-muted pt-5">
            <button
              type="button"
              onClick={() => goToStep(2)}
              className="btn-press rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
            >
              Skip (Use Mock Mode)
            </button>
            <button
              type="button"
              onClick={handleSaveStep1}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-5 py-2.5 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
            >
              <span>Continue to Step 2</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="space-y-6">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
              Step 2 of 5
            </p>
            <h1 className="mt-1 text-2xl font-bold text-text-primary">
              Resume Upload &amp; Profile Extraction
            </h1>
            <p className="mt-1 text-sm text-text-muted">
              Upload your PDF, TXT, or MD resume to generate your local candidate profile (profile.json).
            </p>
          </div>

          <div className="rounded-2xl border border-dashed border-accent-lime/45 bg-bg-base/55 p-6 text-center">
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.txt,.md"
              className="sr-only"
              aria-label="Upload resume in setup"
              onChange={(e) => handleResumeSelected(e.target.files?.[0])}
            />
            <Upload className="mx-auto h-7 w-7 text-accent-lime" aria-hidden="true" />
            <p className="mt-2 text-sm font-medium text-text-primary">
              {profile.resume_filename ?? "sample_candidate_resume.pdf"}
            </p>
            <p className="mt-1 text-xs text-text-muted">
              Sample Data Preview · Supports .pdf, .txt, .md
            </p>
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="btn-press mt-4 rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-semibold text-text-primary hover:border-accent-lime/50"
            >
              Replace Resume File
            </button>
          </div>

          <div className="neo-card space-y-3 rounded-2xl p-4 text-xs">
            <div className="font-semibold text-text-heading">
              Extracted Profile Preview (Sample Data)
            </div>
            <div className="flex flex-wrap gap-1.5">
              {profile.core_skills.slice(0, 10).map((s) => (
                <span
                  key={s}
                  className="rounded-md border border-border-muted bg-bg-base px-2 py-0.5 text-text-secondary"
                >
                  {s}
                </span>
              ))}
            </div>
            <div className="grid grid-cols-1 gap-2 text-text-secondary sm:grid-cols-2">
              <div>
                <span className="text-text-muted">Target Roles: </span>
                {profile.target_titles.slice(0, 3).join(", ")}
              </div>
              <div>
                <span className="text-text-muted">Education: </span>
                {profile.education}
              </div>
            </div>
          </div>

          <div className="flex items-center justify-between border-t border-border-muted pt-5">
            <button
              type="button"
              onClick={() => goToStep(1)}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Back</span>
            </button>
            <button
              type="button"
              onClick={() => {
                apiClient.updateProfile(profile);
                goToStep(3);
              }}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-5 py-2.5 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
            >
              <span>Save &amp; Continue</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="space-y-6">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
              Step 3 of 5
            </p>
            <h1 className="mt-1 text-2xl font-bold text-text-primary">
              Target Preferences
            </h1>
            <p className="mt-1 text-sm text-text-muted">
              Configure target locations, job types, INR compensation floors, and score threshold (config.yaml).
            </p>
          </div>

          <div>
            <div className="text-xs font-medium text-text-secondary">Target Locations</div>
            <div className="mt-2 flex flex-wrap gap-2">
              {locations.map((loc) => (
                <button
                  key={loc}
                  type="button"
                  onClick={() => setLocations(locations.filter((l) => l !== loc))}
                  className="rounded-lg border border-accent-lime/40 bg-accent-lime/15 px-3 py-1 text-xs font-medium text-accent-lime"
                >
                  ✓ {loc}
                </button>
              ))}
              <div className="flex gap-1.5">
                <input
                  aria-label="Add target location"
                  value={newLoc}
                  onChange={(e) => setNewLoc(e.target.value)}
                  placeholder="Add city..."
                  className="w-28 rounded-lg border border-border-muted bg-bg-base px-2.5 py-1 text-xs text-text-primary"
                />
                <button
                  type="button"
                  onClick={() => {
                    if (!newLoc.trim()) return;
                    setLocations([...locations, newLoc.trim().toLowerCase()]);
                    setNewLoc("");
                  }}
                  aria-label="Add location"
                  className="rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1 text-xs text-text-primary"
                >
                  <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex items-center justify-between rounded-xl border border-border-muted bg-bg-base/70 px-4 py-3">
              <span className="text-xs font-semibold text-text-primary">Internships</span>
              <ToggleSwitch
                checked={allowInternships}
                onChange={setAllowInternships}
                label="Include Internships"
              />
            </div>
            <div className="flex items-center justify-between rounded-xl border border-border-muted bg-bg-base/70 px-4 py-3">
              <span className="text-xs font-semibold text-text-primary">Full-Time Entry</span>
              <ToggleSwitch
                checked={allowFullTime}
                onChange={setAllowFullTime}
                label="Include Full-Time Entry"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="setup-min-annual" className="block text-xs font-medium text-text-secondary">
                Minimum Annual Salary (INR / yr)
              </label>
              <input
                id="setup-min-annual"
                type="number"
                value={minAnnual}
                onChange={(e) => setMinAnnual(Number(e.target.value))}
                className="mt-1.5 w-full rounded-xl border border-border-muted bg-bg-base px-3.5 py-2 text-sm tabular-nums text-text-primary"
              />
            </div>
            <div>
              <label htmlFor="setup-min-stipend" className="block text-xs font-medium text-text-secondary">
                Minimum Monthly Stipend (INR / mo)
              </label>
              <input
                id="setup-min-stipend"
                type="number"
                value={minStipend}
                onChange={(e) => setMinStipend(Number(e.target.value))}
                className="mt-1.5 w-full rounded-xl border border-border-muted bg-bg-base px-3.5 py-2 text-sm tabular-nums text-text-primary"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="setup-threshold" className="text-xs font-medium text-text-secondary">
                Minimum Match Score Threshold (Drafting &amp; Digest)
              </label>
              <span className="text-sm font-bold tabular-nums text-accent-lime">
                {scoreThreshold.toFixed(1)} / 10.0
              </span>
            </div>
            <input
              id="setup-threshold"
              type="range"
              min={1}
              max={10}
              step={0.5}
              value={scoreThreshold}
              onChange={(e) => setScoreThreshold(Number(e.target.value))}
              className="mt-2 w-full accent-accent-lime"
            />
            <p className="mt-1 text-xs text-text-muted">
              Jobs scoring ≥ {scoreThreshold.toFixed(1)} receive tailored kits and digest inclusion (5.0–5.9 appear as near-misses).
            </p>
          </div>

          <div className="flex items-center justify-between border-t border-border-muted pt-5">
            <button
              type="button"
              onClick={() => goToStep(2)}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Back</span>
            </button>
            <button
              type="button"
              onClick={handleSaveStep3}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-5 py-2.5 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
            >
              <span>Continue to Step 4</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {step === 4 && (
        <div className="space-y-6">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
              Step 4 of 5 · Optional
            </p>
            <h1 className="mt-1 text-2xl font-bold text-text-primary">
              Email Digest &amp; SMTP Setup
            </h1>
            <p className="mt-1 text-sm text-text-muted">
              Configure daily email delivery via STARTTLS (optional — you can skip this and use the web dashboard only).
            </p>
          </div>

          <div className="flex items-center justify-between rounded-xl border border-border-muted bg-bg-base/70 px-4 py-3">
            <div>
              <div className="text-xs font-semibold text-text-primary">
                Enable Daily Email Digests
              </div>
              <div className="text-[11px] text-text-muted">
                Requires SMTP credentials in .env (never saved to localStorage)
              </div>
            </div>
            <ToggleSwitch
              checked={smtpEnabled}
              onChange={setSmtpEnabled}
              label="Enable Daily Email Digests"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="setup-smtp-host" className="block text-xs font-medium text-text-secondary">
                SMTP Host
              </label>
              <input
                id="setup-smtp-host"
                value={smtpHost}
                onChange={(e) => setSmtpHost(e.target.value)}
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
              />
            </div>
            <div>
              <label htmlFor="setup-smtp-port" className="block text-xs font-medium text-text-secondary">
                SMTP Port
              </label>
              <input
                id="setup-smtp-port"
                type="number"
                value={smtpPort}
                onChange={(e) => setSmtpPort(Number(e.target.value))}
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm tabular-nums text-text-primary"
              />
            </div>
            <div>
              <label htmlFor="setup-smtp-user" className="block text-xs font-medium text-text-secondary">
                SMTP User
              </label>
              <input
                id="setup-smtp-user"
                type="email"
                value={smtpUser}
                onChange={(e) => setSmtpUser(e.target.value)}
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
              />
            </div>
            <div>
              <label htmlFor="setup-smtp-pass" className="block text-xs font-medium text-text-secondary">
                SMTP App Password (never persisted in browser)
              </label>
              <input
                id="setup-smtp-pass"
                type="password"
                value={smtpPass}
                onChange={(e) => setSmtpPass(e.target.value)}
                placeholder="Gmail App Password..."
                className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary placeholder:text-text-muted"
              />
            </div>
          </div>

          <div>
            <label htmlFor="setup-mail-to" className="block text-xs font-medium text-text-secondary">
              Recipient Email (MAIL_TO)
            </label>
            <input
              id="setup-mail-to"
              type="email"
              value={mailTo}
              onChange={(e) => setMailTo(e.target.value)}
              className="mt-1 w-full rounded-xl border border-border-muted bg-bg-base px-3 py-2 text-sm text-text-primary"
            />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={handleTestSMTP}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-semibold text-text-primary hover:border-accent-lime/50"
            >
              <Mail className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Send Test Email</span>
            </button>
            {smtpStatusMsg && (
              <span className="text-xs text-emerald-300">{smtpStatusMsg}</span>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-muted pt-5">
            <button
              type="button"
              onClick={() => goToStep(3)}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Back</span>
            </button>
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={() => handleSaveStep4(true)}
                className="btn-press rounded-xl border border-border-muted bg-bg-card px-4 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
              >
                Skip Email Setup
              </button>
              <button
                type="button"
                onClick={() => handleSaveStep4(false)}
                className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-5 py-2.5 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
              >
                <span>Continue to Step 5</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        </div>
      )}

      {step === 5 && (
        <div className="space-y-6">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-lime">
              Step 5 of 5
            </p>
            <h1 className="mt-1 text-2xl font-bold text-text-primary">
              Verify &amp; First Run
            </h1>
            <p className="mt-1 text-sm text-text-muted">
              Run an offline smoke test (--mock) or a limited live scout (--limit 5) to populate your dashboard.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
            {[
              ["AI Provider", health.llm_configured ? "Ready" : "Mock Mode"],
              ["Candidate Profile", "Sample Ready"],
              ["Preferences", `Score ≥ ${scoreThreshold.toFixed(1)}`],
              ["Email Digest", smtpEnabled ? "Configured" : "Skipped"],
            ].map(([label, state]) => (
              <div
                key={label}
                className="rounded-xl border border-border-muted bg-bg-base/70 p-3"
              >
                <div className="text-text-muted">{label}</div>
                <div className="mt-1 font-semibold text-accent-lime">{state}</div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => handleTriggerFirstRun(true)}
              className="btn-press inline-flex items-center gap-2 rounded-xl bg-accent-lime px-4 py-2.5 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
            >
              <Play className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
              <span>Run Smoke Test (--mock)</span>
            </button>
            <button
              type="button"
              onClick={() => handleTriggerFirstRun(false)}
              className="btn-press inline-flex items-center gap-2 rounded-xl border border-border-muted bg-bg-elevated px-4 py-2.5 text-xs font-medium text-text-primary hover:border-accent-lime/50"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Run Live Scout (--limit 5)</span>
            </button>
            {firstRunDone && (
              <span className="text-xs font-medium text-emerald-300">
                ✓ First run verified
              </span>
            )}
          </div>

          <pre className="overflow-x-auto rounded-xl border border-border-muted bg-bg-base/85 p-4 font-mono text-xs leading-relaxed text-emerald-300/90">
            {runLogs.join("\n")}
          </pre>

          <div className="flex items-center justify-between border-t border-border-muted pt-5">
            <button
              type="button"
              onClick={() => goToStep(4)}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-elevated px-4 py-2 text-xs font-medium text-text-secondary hover:text-text-primary"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Back</span>
            </button>
            <button
              type="button"
              onClick={() => navigate("/")}
              className="btn-press inline-flex items-center gap-1.5 rounded-xl bg-accent-lime px-5 py-2.5 text-xs font-semibold text-bg-base hover:bg-accent-lime-hover"
            >
              <span>Open Dashboard</span>
              <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}
    </SetupWizardShell>
  );
}
