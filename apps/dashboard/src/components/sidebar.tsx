"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  LayoutDashboard,
  FileText,
  FileSpreadsheet,
  Table,
  Settings,
  LifeBuoy,
  LogOut,
  Users,
  Building2,
} from "lucide-react";
import { cn } from "@/lib/cn";
import { FINANCE_APP_NAME } from "@/lib/brand";
import { useAuth } from "@/components/auth-provider";
import { useWorkspace } from "@/components/workspace-provider";

interface NavItem {
  href: string;
  label: string;
  icon: React.ElementType;
}

const PRIMARY_NAV_ITEMS: NavItem[] = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/comprovantes", label: "Comprovantes", icon: FileText },
  { href: "/lancamentos", label: "Lançamentos", icon: FileSpreadsheet },
  { href: "/planilhas", label: "Planilhas", icon: Table },
  { href: "/grupos", label: "Grupos e Membros", icon: Users },
];

const BOTTOM_NAV_ITEMS: NavItem[] = [
  { href: "/configuracoes", label: "Configurações", icon: Settings },
  { href: "/suporte", label: "Suporte", icon: LifeBuoy },
];

export function Sidebar({
  className,
  onNavigate,
}: {
  className?: string;
  onNavigate?: () => void;
} = {}) {
  const pathname = usePathname();
  const router = useRouter();
  const { logout } = useAuth();
  const { workspaces, activeWorkspace, switchWorkspace } = useWorkspace();

  const renderLink = (item: NavItem) => {
    const active =
      pathname === item.href ||
      (item.href !== "/" && pathname.startsWith(item.href));
    const Icon = item.icon;
    return (
      <Link
        key={item.href}
        href={item.href}
        onClick={() => onNavigate?.()}
        data-keep-light={active ? "true" : undefined}
        className={cn(
          "group flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm transition-all",
          active
            ? "bg-white font-semibold text-[#1B2A38] shadow-sm"
            : "text-white/75 hover:bg-[#263B4D] hover:text-white"
        )}
      >
        <Icon
          data-fixed-icon="true"
          style={{ color: active ? "#1B2A38" : "#FFFFFF" }}
          className="h-[18px] w-[18px] shrink-0"
        />
        <span
          style={{ color: active ? "#1B2A38" : undefined }}
          className="truncate"
        >
          {item.label}
        </span>
      </Link>
    );
  };

  return (
    <aside
      className={cn(
        "fixed inset-y-0 left-0 z-40 w-64 bg-[#1B2A38] text-white shadow-xl",
        className
      )}
    >
      <div className="flex h-full flex-col">
        <div className="flex h-16 items-center gap-3 border-b border-white/10 px-5">
          <div
            data-keep-light="true"
            className="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-white p-1 shadow-sm"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/logo.png"
              alt={FINANCE_APP_NAME}
              className="h-full w-full object-contain"
            />
          </div>
          <div className="min-w-0">
            <span className="block truncate text-sm font-bold tracking-tight text-white">
              {FINANCE_APP_NAME}
            </span>
            <span className="block text-[10px] font-medium uppercase tracking-wider text-white/55">
              Gestão Financeira
            </span>
          </div>
        </div>

        {workspaces.length > 0 && (
          <div className="border-b border-white/10 px-3 py-3">
            <label
              htmlFor="workspace-selector"
              className="mb-1 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-white/55"
            >
              <Building2 className="h-3 w-3" />
              <span>Workspace ativo</span>
            </label>
            <select
              id="workspace-selector"
              value={activeWorkspace?.id ?? ""}
              onChange={(e) => {
                const nextId = e.target.value;
                if (nextId && nextId !== activeWorkspace?.id) {
                  void switchWorkspace(nextId);
                }
              }}
              className="w-full rounded-lg border border-white/15 bg-[#263B4D] px-2.5 py-2 text-xs font-medium text-white outline-none focus:border-white/40"
            >
              {workspaces.map((ws) => (
                <option key={ws.id} value={ws.id} className="bg-[#1B2A38] text-white">
                  {ws.type === "personal" ? "👤 " : "🏢 "}
                  {ws.name}
                </option>
              ))}
            </select>
            {activeWorkspace && (
              <span className="mt-1 block text-[10px] text-white/50">
                {activeWorkspace.type === "personal"
                  ? "Espaço privado"
                  : `${activeWorkspace.member_count} membro(s) · ${activeWorkspace.role === "owner" ? "Dono" : "Membro"}`}
              </span>
            )}
          </div>
        )}

        <nav className="flex-1 space-y-1.5 overflow-y-auto px-3 py-5">
          {PRIMARY_NAV_ITEMS.map(renderLink)}
        </nav>

        <div className="space-y-1.5 border-t border-white/10 px-3 py-4">
          {BOTTOM_NAV_ITEMS.map(renderLink)}
        </div>

        <div className="flex h-14 items-center justify-between border-t border-white/10 px-4">
          <span className="text-[11px] font-medium text-white/45">
            Finance OS v0.1.0
          </span>
          <button
            type="button"
            onClick={() => {
              onNavigate?.();
              void logout().then(() => router.push("/login"));
            }}
            aria-label="Sair"
            title="Sair da conta"
            className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-white/75 transition-colors hover:bg-[#E05265]/20 hover:text-white"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Sair</span>
          </button>
        </div>
      </div>
    </aside>
  );
}
