import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { apiClient } from "../api/client";
import { ToastProvider } from "../components/ToastContext";
import { TrackerPage } from "./TrackerPage";

describe("TrackerPage", () => {
  beforeEach(() => {
    apiClient.resetDemoData();
  });

  it("renders all 5 Kanban columns and moves an application between stages", () => {
    render(
      <MemoryRouter>
        <ToastProvider>
          <TrackerPage />
        </ToastProvider>
      </MemoryRouter>
    );

    expect(screen.getByRole("heading", { name: "Saved" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Applied" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Interview" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Offer" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Rejected" })).toBeInTheDocument();

    const stageSelect = screen.getByLabelText(/Move Junior Full Stack Engineer to stage/i);
    fireEvent.change(stageSelect, { target: { value: "applied" } });
    expect(apiClient.getJob("greenhouse:postman:7703019")?.status).toBe("applied");
  });
});
