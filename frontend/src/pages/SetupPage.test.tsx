import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { apiClient } from "../api/client";
import { ToastProvider } from "../components/ToastContext";
import { SetupPage } from "./SetupPage";

describe("SetupPage", () => {
  beforeEach(() => {
    apiClient.resetDemoData();
  });

  it("renders standalone 5-step wizard without sidebar and navigates steps 1 to 5", () => {
    render(
      <MemoryRouter initialEntries={["/setup?step=1"]}>
        <ToastProvider>
          <SetupPage />
        </ToastProvider>
      </MemoryRouter>
    );

    expect(screen.queryByRole("navigation", { name: "Main navigation" })).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Configure AI Provider/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Continue to Step 2/i }));
    expect(screen.getByRole("heading", { name: /Resume Upload/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Save & Continue/i }));
    expect(screen.getByRole("heading", { name: /Target Preferences/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Continue to Step 4/i }));
    expect(screen.getByRole("heading", { name: /Email Digest & SMTP Setup/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Skip Email Setup/i }));
    expect(screen.getByRole("heading", { name: /Verify & First Run/i })).toBeInTheDocument();
  });
});
