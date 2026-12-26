import { beforeEach, describe, expect, it } from "vitest";
import { apiClient } from "./client";

describe("apiClient mock store", () => {
  beforeEach(() => {
    apiClient.resetDemoData();
  });

  it("defaults Mock Mode to ON", () => {
    expect(apiClient.isMockMode()).toBe(true);
    expect(apiClient.getStats().mock_mode).toBe(true);
  });

  it("preserves local status and notes when syncFromCI runs", async () => {
    const firstJob = apiClient.getJobs()[0];
    apiClient.updateJob(firstJob.job_id, {
      status: "interview",
      notes: "Phone screen on Friday",
    });

    const result = await apiClient.syncFromCI();
    expect(result.syncedCount).toBeGreaterThan(0);

    const after = apiClient.getJob(firstJob.job_id);
    expect(after?.status).toBe("interview");
    expect(after?.notes).toBe("Phone screen on Friday");
    expect(after?.draft.fit_summary).toBeTruthy();
  });

  it("never stores API keys or SMTP passwords in localStorage", () => {
    apiClient.updateProviderSettings({
      llm_provider: "gemini",
      has_api_key: true,
      has_smtp_password: true,
    });
    const raw = window.localStorage.getItem("jobscout_sample_demo_v1") ?? "";
    expect(raw).not.toContain("GEMINI_API_KEY");
    expect(raw).not.toContain("SMTP_PASS");
  });
});
