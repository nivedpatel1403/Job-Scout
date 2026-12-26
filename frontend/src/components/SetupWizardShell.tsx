import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Compass, Check, ArrowLeft } from "lucide-react";

interface SetupWizardShellProps {
  currentStep: 1 | 2 | 3 | 4 | 5;
  onSelectStep?: (step: 1 | 2 | 3 | 4 | 5) => void;
  rightBadge?: string;
  children: ReactNode;
}

const STEPS: { step: 1 | 2 | 3 | 4 | 5; label: string }[] = [
  { step: 1, label: "AI Provider" },
  { step: 2, label: "Resume & Profile" },
  { step: 3, label: "Preferences" },
  { step: 4, label: "Email & SMTP" },
  { step: 5, label: "First Run" },
];

export function SetupWizardShell({
  currentStep,
  onSelectStep,
  rightBadge = "Demo Mode · Sample Data",
  children,
}: SetupWizardShellProps) {
  return (
    <div className="app-ambient-bg flex min-h-dvh flex-col text-text-primary">
      <header className="border-b border-border-muted/60 bg-bg-sidebar/70 px-6 py-4 backdrop-blur-md">
        <div className="mx-auto flex max-w-4xl items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-accent-lime/30 bg-accent-lime/15 text-accent-lime">
              <Compass className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <div className="text-base font-bold tracking-tight text-text-primary">
                Job Scout
              </div>
              <div className="text-xs text-text-muted">Local Setup Wizard · v1.1</div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span className="hidden rounded-full border border-border-muted bg-bg-card px-3 py-1 text-xs font-medium text-text-secondary sm:inline-flex">
              {rightBadge}
            </span>
            <Link
              to="/"
              className="btn-press inline-flex items-center gap-1.5 rounded-xl border border-border-muted bg-bg-card px-3 py-1.5 text-xs font-medium text-text-secondary hover:text-text-primary"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Exit Setup</span>
            </Link>
          </div>
        </div>
      </header>

      <main className="flex flex-1 items-center justify-center px-4 py-8">
        <div className="w-full max-w-3xl">
          <div className="glass-panel rounded-2xl p-6 sm:p-8">
            <nav aria-label="Setup steps" className="mb-8">
              <ol className="grid grid-cols-5">
                {STEPS.map(({ step, label }) => {
                  const done = step < currentStep;
                  const active = step === currentStep;
                  return (
                    <li
                      key={step}
                      className="relative flex flex-col items-center px-0.5 text-center sm:px-1"
                    >
                      {step > 1 && (
                        <span
                          aria-hidden="true"
                          className={`pointer-events-none absolute top-4 left-[-0.5px] right-[calc(50%+16px)] h-[2px] -translate-y-1/2 ${
                            step <= currentStep ? "bg-accent-lime/80" : "bg-border-muted"
                          }`}
                        />
                      )}
                      {step < STEPS.length && (
                        <span
                          aria-hidden="true"
                          className={`pointer-events-none absolute top-4 left-[calc(50%+16px)] right-[-0.5px] h-[2px] -translate-y-1/2 ${
                            step < currentStep ? "bg-accent-lime/80" : "bg-border-muted"
                          }`}
                        />
                      )}
                      <button
                        type="button"
                        onClick={() => onSelectStep?.(step)}
                        aria-current={active ? "step" : undefined}
                        className={`relative z-10 flex h-8 w-8 items-center justify-center rounded-full border text-xs font-bold tabular-nums transition-colors ${
                          active
                            ? "border-accent-lime bg-accent-lime text-bg-base"
                            : done
                              ? "border-accent-lime/50 bg-accent-lime/20 text-accent-lime"
                              : "border-border-muted bg-bg-elevated text-text-muted"
                        }`}
                      >
                        {done ? <Check className="h-4 w-4" aria-hidden="true" /> : step}
                      </button>
                      <span
                        className={`mt-1.5 text-[10px] font-medium leading-tight sm:text-[11px] ${
                          active ? "text-text-primary" : "text-text-muted"
                        }`}
                      >
                        {label}
                      </span>
                    </li>
                  );
                })}
              </ol>
            </nav>

            {children}
          </div>
        </div>
      </main>
    </div>
  );
}
