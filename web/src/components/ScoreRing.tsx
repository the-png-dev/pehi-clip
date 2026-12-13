import { useI18n } from "../i18n";
import { cn } from "../lib/cn";

export function ScoreRing({
  score,
  size = 52,
  stroke = 4,
  className,
}: {
  score: number;
  size?: number;
  stroke?: number;
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(100, score));
  const { t } = useI18n();
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const color = clamped >= 80 ? "#F7B541" : clamped >= 60 ? "#F4F2EC" : "#8F8F99";
  return (
    <div
      className={cn("relative shrink-0", className)}
      style={{ width: size, height: size }}
      title={t("score.title", { score: Math.round(clamped) })}
    >
      <svg width={size} height={size} className="-rotate-90">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="rgba(255,255,255,0.12)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${(clamped / 100) * circumference} ${circumference}`}
          className="transition-[stroke-dasharray] duration-700"
        />
      </svg>
      <span
        className="mono-num absolute inset-0 grid place-items-center font-medium text-text"
        style={{ fontSize: size * 0.32 }}
      >
        {Math.round(clamped)}
      </span>
    </div>
  );
}
