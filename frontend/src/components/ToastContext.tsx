import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { CheckCircle2, Info, AlertCircle, X } from "lucide-react";

type ToastKind = "success" | "info" | "error";

export interface ToastAction {
  label: string;
  onClick: () => void;
}

interface ToastItem {
  id: number;
  message: string;
  kind: ToastKind;
  action?: ToastAction;
}

interface ToastContextValue {
  pushToast: (message: string, kind?: ToastKind, action?: ToastAction) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const pushToast = useCallback(
    (message: string, kind: ToastKind = "success", action?: ToastAction) => {
      const id = Date.now() + Math.floor(Math.random() * 1000);
      setToasts((prev) => [...prev.slice(-3), { id, message, kind, action }]);
      window.setTimeout(() => dismiss(id), action ? 5500 : 3500);
    },
    [dismiss]
  );

  return (
    <ToastContext.Provider value={{ pushToast }}>
      {children}
      <div
        aria-live="polite"
        aria-label="Notifications"
        className="pointer-events-none fixed right-4 bottom-4 z-50 flex w-full max-w-sm flex-col gap-2"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            className="glass-panel pointer-events-auto flex items-center justify-between gap-3 rounded-xl px-4 py-3 text-sm text-text-primary"
          >
            <div className="flex min-w-0 items-center gap-2.5">
              {t.kind === "success" && (
                <CheckCircle2 className="h-4 w-4 shrink-0 text-accent-lime" aria-hidden="true" />
              )}
              {t.kind === "info" && (
                <Info className="h-4 w-4 shrink-0 text-sky-300" aria-hidden="true" />
              )}
              {t.kind === "error" && (
                <AlertCircle className="h-4 w-4 shrink-0 text-red-400" aria-hidden="true" />
              )}
              <span className="truncate">{t.message}</span>
            </div>
            <div className="flex shrink-0 items-center gap-1.5">
              {t.action && (
                <button
                  type="button"
                  onClick={() => {
                    t.action?.onClick();
                    dismiss(t.id);
                  }}
                  className="rounded-md border border-accent-lime/40 bg-accent-lime/15 px-2 py-0.5 text-xs font-semibold text-accent-lime hover:bg-accent-lime/25"
                >
                  {t.action.label}
                </button>
              )}
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                aria-label="Dismiss notification"
                className="rounded p-1 text-text-muted hover:text-text-primary"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    return { pushToast: () => {} };
  }
  return ctx;
}
