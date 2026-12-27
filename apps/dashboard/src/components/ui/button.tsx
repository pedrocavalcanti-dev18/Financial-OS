"use client";

import * as React from "react";
import { cn } from "@/lib/cn";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "emerald" | "ghost";
  size?: "sm" | "md" | "lg";
}

export function Button({
  className,
  variant = "default",
  size = "md",
  ...props
}: ButtonProps) {
  const base =
    "inline-flex items-center justify-center rounded-xl font-medium transition-all disabled:pointer-events-none disabled:opacity-50";

  const variants = {
    default:
      "border border-[#E1E7EC] bg-white text-[#1B2A38] shadow-sm hover:border-[#CBD5E1] hover:bg-[#EAF0F3] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1B2A38]/20",
    emerald:
      "bg-[#1B2A38] text-white shadow-sm hover:bg-[#263B4D] active:bg-[#14212C] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1B2A38]/30",
    ghost:
      "bg-transparent text-[#263B4D] hover:bg-[#EAF0F3] hover:text-[#1B2A38] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#1B2A38]/15",
  };

  const sizes = {
    sm: "h-8 px-3 text-xs",
    md: "h-10 px-4 text-sm",
    lg: "h-12 px-6 text-sm",
  };

  return (
    <button
      className={cn(base, variants[variant], sizes[size], className)}
      {...props}
    />
  );
}
