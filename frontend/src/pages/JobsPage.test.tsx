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
});
