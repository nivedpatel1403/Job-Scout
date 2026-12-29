import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { apiClient } from "../api/client";
import { ToastProvider } from "../components/ToastContext";
import { JobsPage } from "./JobsPage";
import { JobDetailPage } from "./JobDetailPage";

describe("JobsPage & JobDetailPage", () => {
  beforeEach(() => {
    apiClient.resetDemoData();
  });

  it("filters jobs by search query on /jobs", () => {
    render(
      <MemoryRouter initialEntries={["/jobs"]}>
        <ToastProvider>
          <JobsPage />
        </ToastProvider>
      </MemoryRouter>
    );

    const search = screen.getByPlaceholderText(/Search title, company, or skills/i);
    fireEvent.change(search, { target: { value: "Zerodha" } });
    expect(screen.getByText(/Associate Backend Engineer \(Python\) at Zerodha/i)).toBeInTheDocument();
  });

  it("renders Application Kit tab on /jobs/:id", () => {
    const first = apiClient.getJobs()[0];
    render(
      <MemoryRouter initialEntries={[`/jobs/${encodeURIComponent(first.job_id)}`]}>
        <ToastProvider>
          <Routes>
            <Route path="/jobs/:id" element={<JobDetailPage />} />
          </Routes>
        </ToastProvider>
      </MemoryRouter>
    );

    expect(screen.getByRole("tab", { name: /Application Kit/i })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    expect(
      screen.getByRole("heading", { name: /Tailored Resume Bullets/i })
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/Cover Note/i)).toBeInTheDocument();
  });

  it("generates an application kit for a job missing one", async () => {
    const manual = apiClient.addManualJob({
      company: "Dataiku",
      title: "Fullstack Engineer",
      location: "Remote",
      url: "https://example.com/dataiku",
      status: "saved",
      notes: "",
    });
    apiClient.updateJob(manual.job_id, {
      draft: {
        fit_summary: "",
        tailored_bullets: [],
        cover_note: "",
        questions_to_ask: [],
        gaps: [],
      },
    });

    render(
      <MemoryRouter initialEntries={[`/jobs?selected=${encodeURIComponent(manual.job_id)}`]}>
        <ToastProvider>
          <JobsPage />
        </ToastProvider>
      </MemoryRouter>
    );

    const genBtn = screen.getByRole("button", { name: /Generate Application Kit/i });
    fireEvent.click(genBtn);
    expect(await screen.findByRole("button", { name: /Regenerate Kit/i })).toBeInTheDocument();
  });

  it("hides applied/archived jobs in active feed and supports Archive + Undo", () => {
    const appliedJob = apiClient.getJobs().find((j) => j.status === "new")!;
    apiClient.updateJob(appliedJob.job_id, { status: "applied" });

    render(
      <MemoryRouter initialEntries={["/jobs"]}>
        <ToastProvider>
          <JobsPage />
        </ToastProvider>
      </MemoryRouter>
    );

    // Applied job is excluded from default "Active (New & Saved)" feed
    expect(screen.queryByRole("button", { name: appliedJob.title })).not.toBeInTheDocument();

    // Archive another active job, then click Undo
    const zerodha = apiClient.getJobs().find((j) => j.company === "Zerodha")!;
    fireEvent.click(screen.getByRole("button", { name: `Archive ${zerodha.title}` }));
    expect(screen.queryByRole("button", { name: zerodha.title })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(screen.getByRole("button", { name: zerodha.title })).toBeInTheDocument();
  });
});
