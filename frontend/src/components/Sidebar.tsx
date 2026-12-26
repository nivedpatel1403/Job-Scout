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
} from "lucide-react";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/jobs", label: "Jobs Feed", icon: Briefcase },
  { to: "/tracker", label: "Application Tracker", icon: Kanban },
  { to: "/runs", label: "Pipeline Runs", icon: Play },
  { to: "/profile", label: "Profile & Resume", icon: UserCheck },
  { to: "/settings", label: "Settings", icon: Settings },
  { to: "/setup", label: "Setup Wizard", icon: Wand2 },
];

export function Sidebar() {
  return (
    <aside className="flex h-screen w-64 shrink-0 flex-col border-r border-border-muted bg-bg-sidebar px-4 py-5">
      <div className="mb-8 flex items-center gap-3 px-2">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent-lime/15 text-accent-lime border border-accent-lime/30">
          <Compass className="h-5 w-5" />
        </div>
        <div>
          <div className="text-base font-bold tracking-tight text-text-primary">
            Job Scout
          </div>
          <div className="text-xs text-text-muted">Local Dashboard</div>
        </div>
      </div>

      <nav className="flex flex-1 flex-col gap-1.5" aria-label="Main navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            className={({ isActive }) =>
              [
                "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors",
                isActive
                  ? "bg-accent-lime/15 text-accent-lime border border-accent-lime/30 shadow-[inset_0_1px_0_rgba(255,255,255,0.06)]"
                  : "text-text-secondary hover:bg-bg-elevated hover:text-text-primary border border-transparent",
              ].join(" ")
            }
          >
            <Icon className="h-4 w-4 shrink-0" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="mt-auto rounded-xl neo-card p-3">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-text-muted">
          System Status
        </div>
        <div className="mt-2 flex items-center gap-2 text-xs text-text-secondary">
          <span className="h-2 w-2 rounded-full bg-accent-lime" aria-hidden="true" />
          <span>Scaffold Ready</span>
        </div>
      </div>
    </aside>
  );
}
