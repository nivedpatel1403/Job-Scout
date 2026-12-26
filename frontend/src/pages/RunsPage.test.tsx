import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { apiClient } from "../api/client";
import { ToastProvider } from "../components/ToastContext";
import { RunsPage } from "./RunsPage";

describe("RunsPage", () => {
  beforeEach(() => {
    apiClient.resetDemoData();
  });

  it("defaults Mock Mode ON and Send Email Digest OFF", () => {
    render(
      <MemoryRouter>
        <ToastProvider>
          <RunsPage />
        </ToastProvider>
      </MemoryRouter>
    );

    expect(screen.getByRole("switch", { name: "Mock Mode" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("switch", { name: "Send Email Digest" })).toHaveAttribute(
      "aria-checked",
      "false"
    );
  });

  it("asks confirmation if Send Email Digest is toggled ON before starting run", () => {
    render(
      <MemoryRouter>
        <ToastProvider>
          <RunsPage />
        </ToastProvider>
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole("switch", { name: "Send Email Digest" }));
    fireEvent.click(screen.getByRole("button", { name: /Start Pipeline Run/i }));
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });
});
