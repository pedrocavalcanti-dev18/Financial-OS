"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CalendarDays,
  KeyRound,
  LockKeyhole,
  LogOut,
  ShieldCheck,
  User as UserIcon,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Field, FormAlert, inputClass } from "@/components/ui/form";
import { changePassword } from "@/lib/finance-api";
import { cn } from "@/lib/cn";

const STATUS_LABEL: Record<string, string> = {
  pending_verification: "Aguardando verificação de e-mail",
  active: "Ativo",
  blocked: "Bloqueado",
  inactive: "Inativo",
};

const STATUS_STYLE: Record<string, string> = {
  pending_verification: "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]",
  active: "border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]",
  blocked: "border-red-500/30 bg-[#FDECEE] text-[#E05265]",
  inactive: "border-white/20 bg-[#F5F7F9] text-[#718096]",
};

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("pt-BR");
}

function validatePassword(password: string): string | null {
  if (password.length < 10) return "A senha deve ter pelo menos 10 caracteres.";
  if (!/[A-Za-zÀ-ÿ]/.test(password)) return "A senha deve conter pelo menos uma letra.";
  if (!/\d/.test(password)) return "A senha deve conter pelo menos um número.";
  if (/\s/.test(password)) return "A senha não pode conter espaços em branco.";
  return null;
}

export default function AccountSettingsPage() {
  const { user, logout, refreshUser } = useAuth();
  const router = useRouter();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (!user) return null;

  const handleChangePassword = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!currentPassword) {
      setError("Informe sua senha atual.");
      return;
    }
    const passwordError = validatePassword(newPassword);
    if (passwordError) {
      setError(passwordError);
      return;
    }
    if (newPassword !== confirmation) {
      setError("A confirmação da nova senha não coincide.");
      return;
    }
    setSubmitting(true);
    try {
      await changePassword({
        current_password: currentPassword,
        new_password: newPassword,
        new_password_confirmation: confirmation,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmation("");
      await logout();
      router.push("/login");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Não foi possível alterar a senha."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#1B2A38]">Minha conta</h1>
          <p className="mt-1 text-sm text-[#718096]">
            Informações do perfil, segurança da conta e gerenciamento de sessão.
          </p>
        </div>
        <Button variant="ghost" onClick={() => void refreshUser()}>
          <ShieldCheck className="mr-2 h-4 w-4" />
          Atualizar dados
        </Button>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <Card>
          <div className="mb-5 flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-full border border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]">
              <UserIcon className="h-5 w-5" />
            </div>
            <div className="min-w-0">
              <h2 className="truncate text-base font-semibold text-[#1B2A38]">
                {user.name}
              </h2>
              <p className="truncate text-xs text-[#718096]">{user.email}</p>
            </div>
          </div>

          <dl className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg border border-border/60 bg-[#F5F7F9] p-3">
              <dt className="text-[10px] uppercase tracking-wider text-[#718096]">
                Perfil
              </dt>
              <dd className="mt-1 text-sm font-medium uppercase text-[#16A36A]">
                {user.role}
              </dd>
            </div>
            <div className="rounded-lg border border-border/60 bg-[#F5F7F9] p-3">
              <dt className="text-[10px] uppercase tracking-wider text-[#718096]">
                Status da conta
              </dt>
              <dd className="mt-1">
                <span
                  className={cn(
                    "inline-flex rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider",
                    STATUS_STYLE[user.account_status] ??
                      "border-white/20 bg-[#F5F7F9] text-[#718096]"
                  )}
                >
                  {STATUS_LABEL[user.account_status] ?? user.account_status}
                </span>
              </dd>
            </div>
            <div className="rounded-lg border border-border/60 bg-[#F5F7F9] p-3">
              <dt className="text-[10px] uppercase tracking-wider text-[#718096]">
                E-mail verificado em
              </dt>
              <dd className="mt-1 text-sm text-[#1B2A38]">
                {user.email_verified_at
                  ? formatDate(user.email_verified_at)
                  : "Pendente"}
              </dd>
            </div>
            <div className="rounded-lg border border-border/60 bg-[#F5F7F9] p-3">
              <dt className="text-[10px] uppercase tracking-wider text-[#718096]">
                Último login
              </dt>
              <dd className="mt-1 flex items-center gap-1.5 text-sm text-[#1B2A38]">
                <CalendarDays className="h-3.5 w-3.5 text-[#718096]" />
                {formatDate(user.last_login_at)}
              </dd>
            </div>
            <div className="rounded-lg border border-border/60 bg-[#F5F7F9] p-3 sm:col-span-2">
              <dt className="text-[10px] uppercase tracking-wider text-[#718096]">
                Conta criada em
              </dt>
              <dd className="mt-1 text-sm text-[#1B2A38]">
                {formatDate(user.created_at)}
              </dd>
            </div>
          </dl>

          <div className="mt-5 flex flex-wrap gap-2">
            {user.role === "admin" && (
              <Link href="/admin/users">
                <Button variant="emerald">
                  <ShieldCheck className="mr-2 h-4 w-4" />
                  Gerenciar usuários
                </Button>
              </Link>
            )}
            <Link href="/configuracoes">
              <Button variant="ghost">Configurações e serviços</Button>
            </Link>
            <Button
              variant="ghost"
              onClick={() => {
                void logout().then(() => router.push("/login"));
              }}
            >
              <LogOut className="mr-2 h-4 w-4" />
              Sair
            </Button>
          </div>
        </Card>

        <Card>
          <div className="mb-4 flex items-center gap-2">
            <LockKeyhole className="h-4 w-4 text-[#16A36A]" />
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
              Alterar senha
            </h2>
          </div>
          <p className="mb-4 text-xs leading-relaxed text-[#718096]">
            Após alterar a senha, todas as sessões ativas serão revogadas e você
            precisará entrar novamente.
          </p>
          {error && (
            <div className="mb-4">
              <FormAlert variant="error">{error}</FormAlert>
            </div>
          )}
          <form onSubmit={handleChangePassword} className="space-y-3.5">
            <Field label="Senha atual" htmlFor="account-current-password">
              <input
                id="account-current-password"
                type="password"
                autoComplete="current-password"
                required
                className={inputClass}
                value={currentPassword}
                onChange={(event) => setCurrentPassword(event.target.value)}
              />
            </Field>
            <Field
              label="Nova senha"
              htmlFor="account-new-password"
              hint="Mínimo de 10 caracteres, com letra e número."
            >
              <input
                id="account-new-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={10}
                className={inputClass}
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
              />
            </Field>
            <Field label="Confirmar nova senha" htmlFor="account-confirm-password">
              <input
                id="account-confirm-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={10}
                className={inputClass}
                value={confirmation}
                onChange={(event) => setConfirmation(event.target.value)}
              />
            </Field>
            <Button
              type="submit"
              variant="emerald"
              className="w-full"
              disabled={
                submitting || !currentPassword || !newPassword || !confirmation
              }
            >
              <KeyRound className="mr-2 h-4 w-4" />
              {submitting ? "Alterando..." : "Alterar senha"}
            </Button>
          </form>
        </Card>
      </div>
    </div>
  );
}
