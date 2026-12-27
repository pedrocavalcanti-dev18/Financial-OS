"use client";

import * as React from "react";
import { cn } from "@/lib/cn";

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  padded?: boolean;
}

export function Card({ className, padded = true, ...props }: CardProps) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-[#E1E7EC] bg-white text-[#1B2A38] shadow-card overflow-hidden",
        padded && "p-6",
        className
      )}
      {...props}
    />
  );
}
