import { NavLink } from "react-router-dom";
import {
  LayoutDashboard,
  Briefcase,
  Kanban,
  Play,
  UserCheck,
  Settings,
  Compass,
  Wand2,
  X,
} from "lucide-react";
import { apiClient } from "../api/client";
import { useDemoRevision } from "../api/useDemoStore";
import { ThemeToggle } from "./ThemeToggle";

interface SidebarProps {
  onNavigate?: () => void;
  showCloseButton?: boolean;
}

export function Sidebar({ onNavigate, showCloseButton = false }: SidebarProps) {
  useDemoRevision();
  const jobs = apiClient.getJobs();
  const health = apiClient.getProviderHealth();
  const jobsFeedCount = jobs.filter((j) => j.status === "new" || j.status === "saved").length;
  const trackerCount = jobs.filter(
    (j) =>
      j.status === "saved" ||
      j.status === "applied" ||
      j.status === "interview" ||
      j.status === "offer" ||
      j.status === "rejected"
  ).length;

  const navItems = [
    { to: "/", label: "Dashboard", icon: LayoutDashboard, badge: null },
    { to: "/jobs", label: "Jobs Feed", icon: Briefcase, badge: jobsFeedCount },
    { to: "/tracker", label: "Application Tracker", icon: Kanban, badge: trackerCount },
    { to: "/runs", label: "Pipeline Runs", icon: Play, badge: null },
    { to: "/profile", label: "Profile & Resume", icon: UserCheck, badge: null },
    { to: "/settings", label: "Settings", icon: Settings, badge: null },
    { to: "/setup", label: "Setup Wizard", icon: Wand2, badge: null },
  ];

  return (
    <aside className="neo-sidebar flex h-full w-64 shrink-0 flex-col border-r border-border-muted px-4 py-5">
      <div className="mb-5 flex shrink-0 items-center justify-between gap-2 px-2">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-accent-lime/30 bg-accent-lime/15 text-accent-lime">
            <Compass className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <div className="text-base font-bold tracking-tight text-text-primary">
              Job Scout
            </div>
            <div className="text-xs text-text-muted">Local Dashboard · v1.1</div>
          </div>
        </div>
        {showCloseButton && (
          <button
            type="button"
            onClick={onNavigate}
            aria-label="Close navigation menu"
            className="rounded-lg p-1.5 text-text-muted hover:bg-bg-elevated hover:text-text-primary md:hidden"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <nav className="pane-scroll flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto pr-0.5" aria-label="Main navigation">
        {navItems.map(({ to, label, icon: Icon, badge }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            onClick={onNavigate}
            className={({ isActive }) =>
              [
                "flex items-center justify-between gap-2 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors",
                isActive
                  ? "neo-nav-active text-accent-lime"
                  : "border border-transparent text-text-secondary hover:bg-bg-elevated/70 hover:text-text-primary",
              ].join(" ")
            }
          >
            <span className="flex items-center gap-3">
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{label}</span>
            </span>
            {badge !== null && (
              <span className="rounded-full border border-border-muted bg-bg-elevated px-2 py-0.5 text-[11px] font-semibold tabular-nums text-text-secondary">
                {badge}
              </span>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="mt-auto">
        <ThemeToggle />
        <div className="rounded-xl neo-card p-3.5">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-text-muted">
          System Status
        </div>
        <ul className="mt-2.5 space-y-1.5 text-xs text-text-secondary">
          <li className="flex items-center gap-2">
            <span
              className={`h-2 w-2 rounded-full ${
                health.llm_configured ? "bg-accent-lime" : "bg-status-amber"
              }`}
              aria-hidden="true"
            />
            <span className="truncate">{health.screen_model}</span>
          </li>
          <li className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-accent-lime" aria-hidden="true" />
            <span className="tabular-nums">{health.boards_count} ATS boards</span>
          </li>
          <li className="flex items-center gap-2">
            <span
              className={`h-2 w-2 rounded-full ${
                health.smtp_configured ? "bg-accent-lime" : "bg-status-unknown"
              }`}
              aria-hidden="true"
            />
            <span>{health.smtp_configured ? "SMTP Active" : "SMTP Not Set"}</span>
          </li>
        </ul>
        </div>
      </div>
    </aside>
  );
}
