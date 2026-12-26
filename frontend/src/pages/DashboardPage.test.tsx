import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { apiClient } from "../api/client";
import { ToastProvider } from "../components/ToastContext";
import { DashboardPage } from "./DashboardPage";

describe("DashboardPage", () => {
  beforeEach(() => {
    apiClient.resetDemoData();
  });

  it("renders Mock Mode ON by default and shows Sync from CI + Last synced", () => {
    render(
      <MemoryRouter>
        <ToastProvider>
          <DashboardPage />
        </ToastProvider>
      </MemoryRouter>
    );

    expect(screen.getByText(/Mock Mode ON/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sync from CI/i })).toBeInTheDocument();
    expect(screen.getByText(/Last synced/i)).toBeInTheDocument();
  });

  it("opens a confirmation dialog before sending digest", () => {
    render(
      <MemoryRouter>
        <ToastProvider>
          <DashboardPage />
        </ToastProvider>
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole("button", { name: /Send Digest/i }));
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(screen.getByText(/Send Email Digest\?/i)).toBeInTheDocument();
  });
});
