"use client";

import { useEffect, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { AuthGate } from "@/components/auth-gate";
import { useAuth } from "@/components/auth-provider";
import { FinancialAccessGuard } from "@/components/financial-access-guard";
import { InstitutionalLanding } from "@/components/institutional-landing";
import { Sidebar } from "@/components/sidebar";
import { Header } from "@/components/header";
import { Spinner } from "@/components/ui/form";
import { cn } from "@/lib/cn";

const PUBLIC_AUTH_PATHS = [
  "/login",
  "/register",
  "/verify-email",
  "/forgot-password",
  "/reset-password",
];

export function AppLayout({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { user, ready } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const isPublicAuth = PUBLIC_AUTH_PATHS.some(
    (path) => pathname === path || pathname.startsWith(`${path}/`)
  );

  useEffect(() => {
    setMobileMenuOpen(false);
  }, [pathname]);

  if (isPublicAuth) {
    return (
      <main data-keep-light="true" className="min-h-screen bg-[#F5F7F9] text-[#1B2A38]">
        {children}
      </main>
    );
  }

  // Raiz "/": visitante não autenticado vê a página pública institucional; autenticado vê o Dashboard
  if (pathname === "/") {
    if (!ready) {
      return (
        <main className="flex min-h-screen items-center justify-center bg-[#F5F7F9]">
          <Spinner label="Carregando Finance OS..." />
        </main>
      );
    }
    if (!user) {
      return <InstitutionalLanding />;
    }
  }

  return (
    <AuthGate>
      <Sidebar
        className={cn(
          "transition-transform duration-200 lg:translate-x-0",
          mobileMenuOpen ? "translate-x-0" : "-translate-x-full"
        )}
        onNavigate={() => setMobileMenuOpen(false)}
      />
      {mobileMenuOpen && (
        <button
          type="button"
          aria-label="Fechar menu"
          onClick={() => setMobileMenuOpen(false)}
          className="fixed inset-0 z-30 cursor-default bg-[#14212C]/50 backdrop-blur-[1px] lg:hidden"
        />
      )}
      <div className="ml-0 flex min-h-screen flex-col bg-[#F5F7F9] lg:ml-64">
        <Header onMenuClick={() => setMobileMenuOpen((open) => !open)} />
        <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 py-5 sm:px-6 sm:py-7">
          <FinancialAccessGuard>{children}</FinancialAccessGuard>
        </main>
      </div>
    </AuthGate>
  );
}
