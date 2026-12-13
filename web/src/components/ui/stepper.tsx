import { useRef, type KeyboardEvent, type ReactNode } from "react";

import { useI18n } from "../../i18n";
import { cn } from "../../lib/cn";

export interface StepperStep {
  id: string;
  label: string;
  badge?: ReactNode;
}

export function Stepper({
  steps,
  value,
  onChange,
  label,
  className,
}: {
  steps: StepperStep[];
  value: string;
  onChange: (id: string) => void;
  label?: string;
  className?: string;
}) {
  const { t } = useI18n();
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const current = Math.max(
    0,
    steps.findIndex((step) => step.id === value),
  );

  const goTo = (position: number) => {
    const bounded = (position + steps.length) % steps.length;
    onChange(steps[bounded].id);
    refs.current[bounded]?.focus();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    switch (event.key) {
      case "ArrowRight":
      case "ArrowDown":
        event.preventDefault();
        goTo(current + 1);
        break;
      case "ArrowLeft":
      case "ArrowUp":
        event.preventDefault();
        goTo(current - 1);
        break;
      case "Home":
        event.preventDefault();
        goTo(0);
        break;
      case "End":
        event.preventDefault();
        goTo(steps.length - 1);
        break;
    }
  };

  return (
    <div
      role="tablist"
      aria-label={label ?? t("common.steps")}
      onKeyDown={onKeyDown}
      className={cn(
        "grid gap-px overflow-hidden rounded-xl border border-line bg-line-soft",
        className,
      )}
      style={{ gridTemplateColumns: `repeat(${steps.length}, minmax(0, 1fr))` }}
    >
      {steps.map((step, position) => {
        const active = position === current;
        const passed = position < current;
        return (
          <button
            key={step.id}
            ref={(node) => {
              refs.current[position] = node;
            }}
            type="button"
            role="tab"
            id={`step-tab-${step.id}`}
            aria-selected={active}
            aria-controls={`step-panel-${step.id}`}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(step.id)}
            className={cn(
              "relative flex flex-col items-start gap-1 bg-panel px-1 pb-2 pt-3 text-left transition-colors sm:px-2",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-amber/60",
              active ? "bg-raised" : "hover:bg-raised/60",
            )}
          >
            <span
              aria-hidden
              className={cn(
                "absolute inset-x-0 top-0 h-[2px] transition-colors duration-300",
                active ? "bg-amber" : passed ? "bg-amber/35" : "bg-line-soft",
              )}
            />
            <span
              className={cn(
                "mono-num text-[8.5px] leading-none tracking-[0.16em]",
                active ? "text-amber" : "text-dim",
              )}
            >
              {String(position + 1).padStart(2, "0")}
            </span>
            <span
              className={cn(
                "w-full truncate text-[9px] font-medium leading-none sm:text-[10px]",
                active ? "text-text" : "text-muted",
              )}
            >
              {step.label}
            </span>
            {step.badge ? (
              <span aria-hidden className="absolute right-1.5 top-2">
                {step.badge}
              </span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
