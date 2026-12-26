interface ToggleSwitchProps {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  id?: string;
}

export function ToggleSwitch({ checked, onChange, label, id }: ToggleSwitchProps) {
  return (
    <button
      id={id}
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 shrink-0 cursor-pointer items-center rounded-full border transition-all ${
        checked
          ? "border-[#84cc16]/60 bg-accent-lime/20"
          : "border-border-muted bg-bg-base/70 neo-inset"
      }`}
    >
      <span
        aria-hidden="true"
        className={`inline-block h-4 w-4 rounded-full transition-transform ${
          checked
            ? "translate-x-5.5 bg-accent-lime shadow-[0_1px_3px_rgba(0,0,0,0.25)]"
            : "translate-x-1 bg-text-muted"
        }`}
      />
    </button>
  );
}
