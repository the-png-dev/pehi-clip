import * as SwitchPrimitive from "@radix-ui/react-switch";

import { cn } from "../../lib/cn";

export function Switch({
  checked,
  onCheckedChange,
  label,
  className,
  disabled,
}: {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label?: string;
  className?: string;
  disabled?: boolean;
}) {
  return (
    <label className={cn("flex cursor-pointer items-center gap-3", className)}>
      <SwitchPrimitive.Root
        checked={checked}
        onCheckedChange={onCheckedChange}
        disabled={disabled}
        className="relative h-6 w-10 shrink-0 rounded-full border border-line bg-raised transition-colors data-[state=checked]:border-amber/40 data-[state=checked]:bg-amber/25"
      >
        <SwitchPrimitive.Thumb className="block h-4 w-4 translate-x-1 rounded-full bg-muted transition-all duration-200 data-[state=checked]:translate-x-5 data-[state=checked]:bg-amber" />
      </SwitchPrimitive.Root>
      {label ? <span className="text-[13px] text-muted">{label}</span> : null}
    </label>
  );
}
