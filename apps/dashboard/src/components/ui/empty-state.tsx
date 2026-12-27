"use client";

import * as React from "react";
import { Package, AlertCircle } from "lucide-react";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

interface EmptyStateProps {
  icon?: React.ElementType;
  title: string;
  description: string;
  className?: string;
}

export function EmptyState({ icon: Icon = Package, title, description, className }: EmptyStateProps) {
  return (
    <Card className={cn("text-center", className)} padded={false}>
      <div className="flex flex-col items-center justify-center py-12">
        <div className="w-16 h-16 rounded-full bg-emerald-dark/10 flex items-center justify-center mb-4">
          <Icon className="w-8 h-8 text-emerald-light" />
        </div>
        <h3 className="text-lg font-semibold text-white">{title}</h3>
        <p className="mt-2 text-text/60 text-sm max-w-xs">{description}</p>
      </div>
    </Card>
  );
}

export function EmptyStateDemo({ title, description }: { title: string; description: string }) {
  return (
    <EmptyState icon={AlertCircle} title={title} description={description} />
  );
}
