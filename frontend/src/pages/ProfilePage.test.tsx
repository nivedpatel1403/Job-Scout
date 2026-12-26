import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { apiClient } from "../api/client";
import { ToastProvider } from "../components/ToastContext";
import { ProfilePage } from "./ProfilePage";

describe("ProfilePage", () => {
  beforeEach(() => {
    apiClient.resetDemoData();
  });

  it("adds a skill and saves updated profile", () => {
    render(
      <MemoryRouter>
        <ToastProvider>
          <ProfilePage />
        </ToastProvider>
      </MemoryRouter>
    );

    const input = screen.getByLabelText("Add new skill");
    fireEvent.change(input, { target: { value: "Kubernetes" } });
    fireEvent.click(screen.getByRole("button", { name: /Add Skill/i }));
    fireEvent.click(screen.getByRole("button", { name: /Save Profile/i }));

    expect(apiClient.getProfile().core_skills).toContain("Kubernetes");
  });
});
