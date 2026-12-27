"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Spinner } from "@/components/ui/form";

export function AuthGate({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (ready && !user) {
      const next = pathname && pathname !== "/login" ? `?next=${encodeURIComponent(pathname)}` : "";
      router.replace(`/login${next}`);
    }
  }, [ready, user, router, pathname]);

  if (!ready || !user) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-black">
        <div className="flex items-center gap-3">
          <ShieldCheck className="h-5 w-5 text-emerald-light" />
          <span className="text-sm text-white/60">
            {!ready ? "Verificando sessão..." : "Redirecionando para o login..."}
          </span>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}

export function PublicOnly({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();
  const router = useRouter();
  const hasRedirected = useRef(false);

  useEffect(() => {
    if (ready && user && !hasRedirected.current) {
      hasRedirected.current = true;
      router.replace("/");
    }
  }, [ready, user, router]);

  if (!ready) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-black">
        <Spinner label="Verificando sessão..." />
      </div>
    );
  }
  if (user) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-black">
        <span className="text-sm text-white/60">Redirecionando...</span>
      </div>
    );
  }
  return <>{children}</>;
}
