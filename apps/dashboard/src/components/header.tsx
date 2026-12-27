"use client";

import Link from "next/link";
import { Bell, Menu, Moon, Sun, User as UserIcon } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { useTheme } from "@/components/theme-provider";
import { useWorkspace } from "@/components/workspace-provider";
import { getMyAvatarUrl } from "@/lib/finance-api";

export function Header({ onMenuClick }: { onMenuClick?: () => void }) {
  const { user, avatarVersion } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const { activeWorkspace } = useWorkspace();

  const displayName =
    activeWorkspace?.type === "business" && activeWorkspace.name
      ? activeWorkspace.name
      : user?.name?.trim() || "Usuário";
  const isDark = theme === "dark";

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center border-b border-[#E1E7EC] bg-white/90 px-4 backdrop-blur sm:px-6">
      <button
        type="button"
        onClick={onMenuClick}
        aria-label="Abrir menu"
        className="mr-3 inline-flex h-9 w-9 items-center justify-center rounded-xl border border-[#E1E7EC] bg-white text-[#1B2A38] transition-colors hover:bg-[#EAF0F3] lg:hidden"
      >
        <Menu className="h-4 w-4" />
      </button>

      <div className="ml-auto flex items-center gap-2.5 sm:gap-3">
        <button
          type="button"
          onClick={() => void toggleTheme()}
          aria-label={isDark ? "Ativar tema claro" : "Ativar tema escuro"}
          title={isDark ? "Ativar tema claro" : "Ativar tema escuro"}
          className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-[#E1E7EC] bg-white px-2.5 text-xs font-medium text-[#1B2A38] transition-colors hover:bg-[#EAF0F3]"
        >
          {isDark ? (
            <Sun className="h-4 w-4 text-[#E8AD42]" />
          ) : (
            <Moon className="h-4 w-4 text-[#263B4D]" />
          )}
          <span className="hidden md:inline">
            {isDark ? "Claro" : "Escuro"}
          </span>
        </button>

        <button
          type="button"
          aria-label="Notificações"
          className="hidden h-9 w-9 items-center justify-center rounded-xl border border-[#E1E7EC] bg-white text-[#718096] transition-colors hover:bg-[#EAF0F3] hover:text-[#1B2A38] sm:inline-flex"
        >
          <Bell className="h-4 w-4" />
        </button>

        <Link
          href="/configuracoes?tab=conta"
          title="Configurações da conta"
          className="flex items-center gap-2.5 rounded-xl border border-[#E1E7EC] bg-white px-2.5 py-1.5 shadow-sm transition-colors hover:border-[#344B5D]/40 hover:bg-[#F5F7F9] sm:px-3"
        >
          <span className="flex h-7 w-7 shrink-0 items-center justify-center overflow-hidden rounded-full bg-[#EAF0F3] text-[#1B2A38]">
            {user?.has_avatar ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={getMyAvatarUrl(avatarVersion)}
                alt={displayName}
                className="h-full w-full object-cover"
              />
            ) : (
              <UserIcon className="h-3.5 w-3.5" />
            )}
          </span>
          <span className="max-w-[160px] truncate text-xs font-semibold text-[#1B2A38] sm:max-w-[220px]">
            Bem-vindo, {displayName}
          </span>
        </Link>
      </div>
    </header>
  );
}
