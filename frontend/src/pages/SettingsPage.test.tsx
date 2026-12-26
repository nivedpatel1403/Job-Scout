import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { apiClient } from "../api/client";
import { ToastProvider } from "../components/ToastContext";
import { SettingsPage } from "./SettingsPage";

describe("SettingsPage", () => {
  beforeEach(() => {
    apiClient.resetDemoData();
  });

  it("switches tabs and confirms before resetting defaults", () => {
    render(
      <MemoryRouter>
        <ToastProvider>
          <SettingsPage />
        </ToastProvider>
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole("tab", { name: /Company Boards/i }));
    expect(screen.getByText(/Add Custom ATS Board/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Reset to Defaults/i }));
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });
});
