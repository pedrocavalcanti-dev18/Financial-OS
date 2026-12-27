"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Clock, ShieldAlert } from "lucide-react";
import { useWorkspace } from "@/components/workspace-provider";

const FINANCIAL_ROUTE_PREFIXES = [
  "/comprovantes",
  "/lancamentos",
  "/planilhas",
  "/relatorios",
  "/transacoes",
];

const ACTION_BUTTON_CLASS =
  "inline-flex h-10 items-center justify-center whitespace-nowrap rounded-xl border border-[#E1E7EC] bg-[#EAF0F3] px-4 text-sm font-semibold text-[#1B2A38] transition-colors hover:bg-[#F5F7F9]";

function isFinancialRoute(pathname: string): boolean {
  if (pathname === "/") return true;
  return FINANCIAL_ROUTE_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`)
  );
}

export function FinancialAccessGuard({
  children,
}: {
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const { activeWorkspace, workspaces, switchWorkspace } = useWorkspace();

  const access = activeWorkspace?.financial_access;
  const isBlocked =
    isFinancialRoute(pathname) &&
    activeWorkspace?.type === "business" &&
    access?.allowed === false;

  if (!isBlocked) {
    return <>{children}</>;
  }

  const personalWorkspace = workspaces.find((ws) => ws.type === "personal");

  return (
    <div className="mx-auto my-10 w-full max-w-2xl rounded-2xl border border-[#E1E7EC] bg-white px-6 py-8 text-center shadow-sm sm:px-8 sm:py-10">
      <div className="flex flex-col items-center">
        <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-[#FEF6E7] text-[#9A6700]">
          <ShieldAlert className="h-6 w-6" />
        </div>

        <h1 className="mt-4 text-lg font-bold text-[#1B2A38] sm:text-xl">
          Acesso financeiro indisponível
        </h1>

        <p className="mt-2 text-sm text-[#718096]">
          O acesso está bloqueado neste momento.
        </p>

        {access.next_allowed_label && (
          <div className="mt-3 inline-flex items-center justify-center gap-2 text-sm font-medium text-[#1B2A38]">
            <Clock className="h-4 w-4 shrink-0 text-[#16A36A]" />
            <span>Próximo acesso: {access.next_allowed_label}.</span>
          </div>
        )}
      </div>

      <div className="mt-7 flex flex-wrap items-center justify-center gap-3 border-t border-[#E1E7EC] pt-6">
        {personalWorkspace && (
          <button
            type="button"
            onClick={() => void switchWorkspace(personalWorkspace.id)}
            className={ACTION_BUTTON_CLASS}
          >
            Ir para Meu espaço pessoal
          </button>
        )}
        <Link href="/grupos" className={ACTION_BUTTON_CLASS}>
          Ver Grupos e Membros
        </Link>
        <Link href="/suporte" className={ACTION_BUTTON_CLASS}>
          Suporte
        </Link>
      </div>
    </div>
  );
}
