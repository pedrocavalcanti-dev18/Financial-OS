import type { ReactNode } from "react";
import { Card } from "@/components/ui/card";
import { FINANCE_APP_NAME, FINANCE_APP_TAGLINE } from "@/lib/brand";
import { cn } from "@/lib/cn";

export function AuthPageShell({
  title,
  subtitle,
  children,
  footer,
  wide = false,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  return (
    <div
      data-keep-light="true"
      className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[#F5F7F9] px-4 py-10 text-[#1B2A38]"
    >
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-70"
        style={{
          background:
            "radial-gradient(circle at 18% 8%, rgba(27,42,56,0.08), transparent 36%), radial-gradient(circle at 85% 92%, rgba(52,75,93,0.08), transparent 38%)",
        }}
      />
      <div
        className={cn(
          "relative w-full",
          wide ? "max-w-lg" : "max-w-md"
        )}
      >
        <div className="mb-5 flex items-center justify-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center overflow-hidden rounded-xl border border-[#E1E7EC] bg-white p-1.5 shadow-sm">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/logo.png"
              alt={FINANCE_APP_NAME}
              className="h-full w-full object-contain"
            />
          </div>
          <span className="text-base font-bold uppercase tracking-[0.14em] text-[#1B2A38]">
            {FINANCE_APP_NAME}
          </span>
        </div>

        <Card className="border-[#E1E7EC] bg-white p-6 shadow-card sm:p-7">
          <h1 className="text-xl font-bold text-[#1B2A38] sm:text-2xl">
            {title}
          </h1>
          <p className="mt-1.5 text-sm leading-relaxed text-[#718096]">
            {subtitle}
          </p>
          <div className="mt-6">{children}</div>
        </Card>

        {footer && (
          <div className="mt-4 text-center text-sm text-[#718096]">{footer}</div>
        )}

        <p className="mt-5 text-center text-[11px] leading-relaxed text-[#94A3B8]">
          {FINANCE_APP_TAGLINE}. Acesso protegido por senha Argon2id, cookies
          HttpOnly e proteção CSRF.
        </p>
      </div>
    </div>
  );
}
