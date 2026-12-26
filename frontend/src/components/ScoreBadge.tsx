interface ScoreBadgeProps {
  score: number;
  threshold?: number;
  nearMissThreshold?: number;
  compact?: boolean;
}

export function ScoreBadge({
  score,
  threshold = 6.0,
  nearMissThreshold = 5.0,
  compact = false,
}: ScoreBadgeProps) {
  let label = "Low Fit";
  let classes =
    "bg-[#ef4444] text-white border-[#f87171]/40 shadow-[0_2px_6px_rgba(0,0,0,0.18)]";

  if (score >= threshold) {
    label = "High Fit";
    classes =
      "bg-[#b5e853] text-[#0b120d] border-[#9fd63d]/60 shadow-[0_2px_6px_rgba(0,0,0,0.18)]";
  } else if (score >= nearMissThreshold) {
    label = "Mid Fit";
    classes =
      "bg-[#f59e0b] text-[#0b120d] border-[#fbbf24]/50 shadow-[0_2px_6px_rgba(0,0,0,0.18)]";
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-bold tabular-nums whitespace-nowrap ${classes}`}
    >
      <span>{score.toFixed(1)} / 10</span>
      {!compact && <span>{label}</span>}
    </span>
  );
}
