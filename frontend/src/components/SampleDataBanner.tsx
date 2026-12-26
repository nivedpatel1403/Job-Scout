import { FlaskConical, RotateCcw } from "lucide-react";
import { apiClient } from "../api/client";
import { useToast } from "./ToastContext";

export function SampleDataBanner() {
  const { pushToast } = useToast();
  if (!apiClient.isSampleMode()) {
    return null;
  }

  function handleReset() {
    apiClient.resetDemoData();
    pushToast("Sample demo data reset to defaults", "info");
  }

  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border-muted bg-bg-elevated/70 px-3.5 py-2 text-xs text-text-secondary">
      <div className="flex items-center gap-2">
        <FlaskConical className="h-3.5 w-3.5 shrink-0 text-accent-lime" aria-hidden="true" />
        <span>
          <strong className="font-semibold text-text-primary">Sample Data (Mock API):</strong>{" "}
          Showing entry-level &amp; intern sample data. No real credentials or personal profile data are stored.
        </span>
      </div>
      <button
        type="button"
        onClick={handleReset}
        className="btn-press inline-flex items-center gap-1.5 rounded-lg border border-border-muted bg-bg-card px-2.5 py-1 text-xs font-medium text-text-secondary hover:border-accent-lime/40 hover:text-text-primary"
      >
        <RotateCcw className="h-3 w-3" aria-hidden="true" />
        Reset Sample Data
      </button>
    </div>
  );
}
