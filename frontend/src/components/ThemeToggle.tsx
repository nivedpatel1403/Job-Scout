import { Moon, Sun } from "lucide-react";
import { useTheme } from "./ThemeContext";

export function ThemeToggle() {
  const { theme, setTheme } = useTheme();

  return (
    <div className="neo-card mb-3 flex items-center justify-between gap-2 rounded-xl px-3 py-2.5">
      <div>
        <div className="text-[11px] font-semibold text-text-secondary">Theme:</div>
        <div className="text-[11px] text-text-muted">
          {theme === "dark" ? "Dark" : "Light"} / {theme === "dark" ? "Light" : "Dark"}
        </div>
      </div>

      <div
        role="group"
        aria-label="Theme mode"
        className="neo-inset inline-flex items-center gap-0.5 rounded-full border border-border-muted p-0.5"
      >
        <button
          type="button"
          onClick={() => setTheme("light")}
          aria-pressed={theme === "light"}
          aria-label="Switch to Light theme"
          className={`flex h-7 w-7 items-center justify-center rounded-full transition-colors ${
            theme === "light"
              ? "bg-accent-lime text-[#0b120d]"
              : "text-text-muted hover:text-text-primary"
          }`}
        >
          <Sun className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
        <button
          type="button"
          onClick={() => setTheme("dark")}
          aria-pressed={theme === "dark"}
          aria-label="Switch to Dark theme"
          className={`flex h-7 w-7 items-center justify-center rounded-full transition-colors ${
            theme === "dark"
              ? "bg-accent-lime text-[#0b120d]"
              : "text-text-muted hover:text-text-primary"
          }`}
        >
          <Moon className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
