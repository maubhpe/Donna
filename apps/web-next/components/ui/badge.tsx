import type { HTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors",
  {
    variants: {
      variant: {
        default: "border-transparent bg-[var(--elevated)] text-[var(--fg)]",
        secondary: "border-[var(--border)] text-[var(--muted)]",
        ok: "border-transparent bg-[color-mix(in_srgb,var(--ok)_25%,transparent)] text-[var(--ok)]",
        danger: "border-transparent bg-[color-mix(in_srgb,var(--danger)_25%,transparent)] text-[var(--danger)]",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export function Badge({
  className,
  variant,
  ...props
}: HTMLAttributes<HTMLDivElement> & VariantProps<typeof badgeVariants>) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />;
}
