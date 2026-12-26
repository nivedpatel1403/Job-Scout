import type { RequirementStatus } from "../api/types";

interface RequirementBadgeProps {
  status: RequirementStatus;
}

const CONFIG: Record<RequirementStatus, { label: string; classes: string }> = {
  met: {
    label: "MET",
    classes: "bg-[#16a34a] text-white border-[#22c55e]/45 shadow-[0_2px_6px_rgba(0,0,0,0.18)]",
  },
  partial: {
    label: "PARTIAL",
    classes: "bg-[#f59e0b] text-[#0b120d] border-[#fbbf24]/50 shadow-[0_2px_6px_rgba(0,0,0,0.18)]",
  },
  missing: {
    label: "MISSING",
    classes: "bg-[#ef4444] text-white border-[#f87171]/45 shadow-[0_2px_6px_rgba(0,0,0,0.18)]",
  },
  unknown: {
    label: "UNKNOWN",
    classes: "bg-[#475569] text-[#f8fafc] border-[#64748b]/50 shadow-[0_2px_6px_rgba(0,0,0,0.18)]",
  },
};

export function RequirementBadge({ status }: RequirementBadgeProps) {
  const { label, classes } = CONFIG[status];
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-bold tracking-wide uppercase whitespace-nowrap ${classes}`}
    >
      {label}
    </span>
  );
}
