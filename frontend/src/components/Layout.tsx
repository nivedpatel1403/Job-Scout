import { useState } from "react";
import { Outlet } from "react-router-dom";
import { Compass, Menu } from "lucide-react";
import { Sidebar } from "./Sidebar";
import { SampleDataBanner } from "./SampleDataBanner";

export function Layout() {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="app-ambient-bg flex min-h-dvh text-text-primary">
      <div className="hidden md:block">
        <div className="sticky top-0">
          <Sidebar />
        </div>
      </div>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
          <div
            className="fixed inset-0 bg-black/65 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <div className="relative z-10">
            <Sidebar showCloseButton onNavigate={() => setMobileOpen(false)} />
          </div>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-border-muted bg-bg-sidebar/90 px-4 py-3 backdrop-blur-md md:hidden">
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

        <main className="flex-1 px-4 py-5 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-[1400px]">
            <SampleDataBanner />
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
