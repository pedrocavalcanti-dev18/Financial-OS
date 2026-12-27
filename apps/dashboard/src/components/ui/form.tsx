import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export const inputClass =
  "flex w-full rounded-xl border border-[#E1E7EC] bg-white px-3.5 py-2.5 text-sm text-[#1B2A38] placeholder:text-[#94A3B8] shadow-sm transition-colors focus:border-[#1B2A38] focus:outline-none focus:ring-2 focus:ring-[#1B2A38]/15 disabled:cursor-not-allowed disabled:bg-[#F5F7F9] disabled:text-[#718096] disabled:opacity-75";

export const selectClass =
  "rounded-xl border border-[#E1E7EC] bg-white px-3 py-2 text-xs font-medium text-[#1B2A38] shadow-sm focus:border-[#1B2A38] focus:outline-none focus:ring-2 focus:ring-[#1B2A38]/15 disabled:cursor-not-allowed disabled:opacity-60";

export function Field({
  label,
  htmlFor,
  hint,
  error,
  children,
  className,
}: {
  label: string;
  htmlFor: string;
  hint?: string;
  error?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("space-y-1.5", className)}>
      <label
        htmlFor={htmlFor}
        className="block text-xs font-semibold uppercase tracking-wider text-[#718096]"
      >
        {label}
      </label>
      {children}
      {hint && !error && <p className="text-xs text-[#718096]">{hint}</p>}
      {error && <p className="text-xs font-medium text-[#E05265]">{error}</p>}
    </div>
  );
}

export function FormAlert({
  variant = "error",
  children,
}: {
  variant?: "error" | "success" | "warning" | "info";
  children: ReactNode;
}) {
  const styles = {
    error: "border-[#E05265]/30 bg-[#FDECEE] text-[#B91C32]",
    success: "border-[#16A36A]/30 bg-[#E8F7F0] text-[#0F7A4F]",
    warning: "border-[#E8AD42]/40 bg-[#FEF6E7] text-[#9A6700]",
    info: "border-[#1B2A38]/20 bg-[#EAF0F3] text-[#1B2A38]",
  } as const;
  return (
    <div
      role={variant === "error" ? "alert" : "status"}
      className={cn("rounded-xl border px-4 py-3 text-sm font-medium", styles[variant])}
    >
      {children}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 py-8">
      <div className="h-9 w-9 animate-spin rounded-full border-4 border-[#EAF0F3] border-t-[#1B2A38]" />
      {label && <p className="text-xs font-medium text-[#718096]">{label}</p>}
    </div>
  );
}
