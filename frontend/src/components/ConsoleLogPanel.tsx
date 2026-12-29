import { useRef, useState } from "react";
import { ArrowDownToLine, Check, Copy } from "lucide-react";

interface ConsoleLogPanelProps {
  logs: string[];
  maxHeightClass?: string;
  emptyText?: string;
}

/**
 * Scrollable monospace pipeline console well with theme-matched thin scrollbars,
 * quick jump-to-bottom navigation, and one-click copy.
 */
export function ConsoleLogPanel({
  logs,
  maxHeightClass = "max-h-64",
  emptyText = "No pipeline log output recorded yet.",
}: ConsoleLogPanelProps) {
  const preRef = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);

  const hasContent = logs.length > 0;

  function scrollToBottom() {
    const el = preRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }

  async function handleCopy() {
    if (!hasContent) return;
    try {
      await navigator.clipboard.writeText(logs.join("\n"));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Ignore clipboard failures in restricted contexts
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-text-muted">
        <span className="tabular-nums">
          {logs.length} {logs.length === 1 ? "line" : "lines"}
        </span>
        {hasContent && (
          <div className="flex items-center gap-1.5">
            {logs.length > 8 && (
              <button
                type="button"
                onClick={scrollToBottom}
                className="btn-press inline-flex items-center gap-1 rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1 text-[11px] font-medium text-text-secondary hover:text-text-primary"
              >
                <ArrowDownToLine className="h-3 w-3" aria-hidden="true" />
                <span>Jump to Latest</span>
              </button>
            )}
            <button
              type="button"
              onClick={handleCopy}
              aria-label="Copy console logs"
              className="btn-press inline-flex items-center gap-1 rounded-lg border border-border-muted bg-bg-elevated px-2.5 py-1 text-[11px] font-medium text-text-secondary hover:text-text-primary"
            >
              {copied ? (
                <Check className="h-3 w-3 text-accent-lime" aria-hidden="true" />
              ) : (
                <Copy className="h-3 w-3" aria-hidden="true" />
              )}
              <span>{copied ? "Copied" : "Copy"}</span>
            </button>
          </div>
        )}
      </div>

      <pre
        ref={preRef}
        tabIndex={0}
        aria-label="Pipeline console output"
        className={`pane-scroll ${maxHeightClass} overflow-y-auto overflow-x-auto rounded-xl border border-border-muted bg-bg-base/85 p-3.5 font-mono text-xs leading-relaxed text-emerald-300/90`}
      >
        {hasContent ? logs.join("\n") : emptyText}
      </pre>
    </div>
  );
}
