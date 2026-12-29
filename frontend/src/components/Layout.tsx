import { useState } from "react";
import { Outlet } from "react-router-dom";
import { Compass, Menu } from "lucide-react";
import { Sidebar } from "./Sidebar";
import { SampleDataBanner } from "./SampleDataBanner";

export function Layout() {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="app-ambient-bg flex min-h-dvh text-text-primary md:h-dvh md:overflow-hidden">
      <div className="hidden shrink-0 md:flex md:h-full">
        <Sidebar />
      </div>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div
            className="fixed inset-0 bg-black/65 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10 h-dvh">
            <Sidebar showCloseButton onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col md:min-h-0">
        <header className="sticky top-0 z-30 flex shrink-0 items-center justify-between border-b border-border-muted bg-bg-sidebar/90 px-4 py-3 backdrop-blur-md md:hidden">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-accent-lime/30 bg-accent-lime/15 text-accent-lime">
              <Compass className="h-4 w-4" aria-hidden="true" />
            </div>
            <span className="text-sm font-bold text-text-primary">Job Scout</span>
          </div>
          <button
            type="button"
            onClick={() => setMobileOpen(true)}
            aria-label="Open navigation menu"
            className="rounded-lg border border-border-muted bg-bg-card p-2 text-text-secondary hover:text-text-primary"
          >
            <Menu className="h-4 w-4" aria-hidden="true" />
          </button>
        </header>

        <main className="pane-scroll flex min-w-0 flex-1 flex-col px-4 py-5 sm:px-6 md:min-h-0 md:overflow-y-auto lg:px-8">
          <div className="mx-auto flex w-full max-w-[1400px] flex-1 flex-col lg:min-h-0">
            <SampleDataBanner />
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
