interface PlaceholderPageProps {
  title: string;
  subtitle: string;
}

export function PlaceholderPage({ title, subtitle }: PlaceholderPageProps) {
  return (
    <section className="mx-auto max-w-5xl space-y-6">
      <header className="space-y-1">
        <p className="text-xs font-semibold uppercase tracking-wider text-accent-lime">
          Job Scout
        </p>
        <h1 className="text-3xl font-bold tracking-tight text-text-primary">
          {title}
        </h1>
        <p className="text-sm text-text-muted">{subtitle}</p>
      </header>

      <div className="glass-panel rounded-2xl p-6">
        <div className="inline-flex items-center gap-2 rounded-full border border-border-muted bg-bg-elevated px-3 py-1 text-xs font-medium text-text-secondary">
          <span className="h-2 w-2 rounded-full bg-accent-lime" aria-hidden="true" />
          <span>Empty Route Scaffold</span>
        </div>
        <p className="mt-3 text-sm text-text-secondary">
          This route is wired into the consistent sidebar and themed with the{" "}
          <code className="rounded bg-bg-base px-1.5 py-0.5 text-accent-lime">
            DESIGNREF.png
          </code>{" "}
          palette. Features will be implemented in the next phase.
        </p>
      </div>
    </section>
  );
}
