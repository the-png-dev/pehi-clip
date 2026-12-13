import { cva, type VariantProps } from "class-variance-authority";
import type { ButtonHTMLAttributes } from "react";

import { cn } from "../../lib/cn";

export const buttonVariants = cva(
  "inline-flex select-none items-center justify-center gap-2 rounded-full font-medium transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber/60 focus-visible:ring-offset-2 focus-visible:ring-offset-canvas disabled:pointer-events-none disabled:opacity-40 active:translate-y-px",
  {
    variants: {
      variant: {
        primary: "bg-amber text-ink hover:bg-[#ffc65c] shadow-[0_0_0_1px_rgba(247,181,65,0.35),0_10px_30px_-14px_rgba(247,181,65,0.55)]",
        secondary:
          "border border-line bg-raised text-text hover:border-[#3a3a44] hover:bg-panel",
        ghost: "text-muted hover:bg-raised hover:text-text",
        danger: "border border-coral/30 text-coral hover:bg-coral/10",
        quiet: "text-muted hover:text-text",
      },
      size: {
        sm: "h-8 px-3.5 text-xs",
        md: "h-10 px-5 text-sm",
        lg: "h-12 px-6 text-[15px]",
        icon: "h-9 w-9",
      },
    },
    defaultVariants: { variant: "secondary", size: "md" },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export function Button({ className, variant, size, type = "button", ...props }: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  );
}
