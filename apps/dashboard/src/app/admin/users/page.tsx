"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  History,
  Lock,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Unlock,
  Users,
  X,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { FormAlert, Spinner, selectClass } from "@/components/ui/form";
import {
  blockFinanceUser,
  getFinanceUserHistory,
  listFinanceUsers,
  revokeFinanceUserSessions,
  unblockFinanceUser,
  updateFinanceUserRole,
  type AccessHistoryResponse,
  type AccountStatus,
  type FinanceAdminUser,
  type FinanceRole,
} from "@/lib/finance-api";
import { cn } from "@/lib/cn";

const STATUS_LABEL: Record<AccountStatus, string> = {
  pending_verification: "Aguardando verificação",
  active: "Ativo",
  blocked: "Bloqueado",
  inactive: "Inativo",
};

const STATUS_STYLE: Record<AccountStatus, string> = {
  pending_verification: "border-amber-500/30 bg-[#FEF6E7] text-[#9A6700]",
  active: "border-[#16A36A]/30 bg-[#E8F7F0] text-[#16A36A]",
  blocked: "border-red-500/30 bg-[#FDECEE] text-[#E05265]",
  inactive: "border-white/20 bg-[#F5F7F9] text-[#718096]",
};

const ACTION_LABEL: Record<string, string> = {
  "auth.login": "Login realizado",
  "auth.login_failed": "Tentativa de login falhou",
  "auth.logout": "Logout / sessão revogada",
  "auth.refresh": "Sessão renovada",
  "auth.refresh_issued": "Nova sessão emitida",
  "auth.registered": "Cadastro recebido",
  "auth.email_verified": "E-mail confirmado",
  "auth.verification_failed": "Código de verificação incorreto",
  "auth.verification_resent": "Código reenviado",
  "auth.password_reset_requested": "Redefinição de senha solicitada",
  "auth.password_reset": "Senha redefinida",
  "auth.password_changed": "Senha alterada",
  "auth.bootstrap_admin": "Administrador inicial configurado",
  "user.created": "Usuário criado",
  "user.role_changed": "Permissão alterada",
  "user.blocked": "Conta bloqueada",
  "user.unblocked": "Conta desbloqueada",
  "user.sessions_revoked": "Sessões revogadas",
};

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("pt-BR");
}

export default function AdminUsersPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [users, setUsers] = useState<FinanceAdminUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [historyUserId, setHistoryUserId] = useState<string | null>(null);
  const [history, setHistory] = useState<AccessHistoryResponse | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [search, setSearch] = useState("");

  const loadUsers = useCallback(async () => {
    if (!isAdmin) {
      setLoading(false);
      return;
    }
    setError(null);
    try {
      const data = await listFinanceUsers();
      setUsers(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao carregar usuários"
      );
    } finally {
      setLoading(false);
    }
  }, [isAdmin]);

  useEffect(() => {
    void loadUsers();
  }, [loadUsers]);

  const filteredUsers = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return users;
    return users.filter(
      (item) =>
        item.name.toLowerCase().includes(term) ||
        item.email.toLowerCase().includes(term)
    );
  }, [users, search]);

  const counts = useMemo(
    () => ({
      total: users.length,
      active: users.filter((item) => item.account_status === "active").length,
      pending: users.filter(
        (item) => item.account_status === "pending_verification"
      ).length,
      blocked: users.filter((item) => item.account_status === "blocked").length,
    }),
    [users]
  );

  const replaceUser = (updated: FinanceAdminUser) => {
    setUsers((current) =>
      current.map((item) => (item.id === updated.id ? updated : item))
    );
  };

  const handleRoleChange = async (target: FinanceAdminUser, role: FinanceRole) => {
    setError(null);
    setNotice(null);
    setPending(`${target.id}:role`);
    try {
      const updated = await updateFinanceUserRole(target.id, role);
      replaceUser(updated);
      setNotice(`Permissão de ${target.email} alterada para ${role}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao alterar permissão");
      await loadUsers();
    } finally {
      setPending(null);
    }
  };

  const handleBlockToggle = async (target: FinanceAdminUser) => {
    setError(null);
    setNotice(null);
    if (!target.is_blocked) {
      if (
        !window.confirm(
          `Bloquear ${target.email}? Todas as sessões ativas serão revogadas.`
        )
      ) {
        return;
      }
    }
    setPending(`${target.id}:block`);
    try {
      const updated = target.is_blocked
        ? await unblockFinanceUser(target.id)
        : await blockFinanceUser(target.id, "Bloqueado pelo painel administrativo");
      replaceUser(updated);
      setNotice(
        target.is_blocked
          ? `Conta ${target.email} desbloqueada.`
          : `Conta ${target.email} bloqueada e sessões revogadas.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao atualizar bloqueio");
      await loadUsers();
    } finally {
      setPending(null);
    }
  };

  const handleRevokeSessions = async (target: FinanceAdminUser) => {
    setError(null);
    setNotice(null);
    if (!window.confirm(`Revogar todas as sessões de ${target.email}?`)) return;
    setPending(`${target.id}:revoke`);
    try {
      const response = await revokeFinanceUserSessions(target.id);
      setNotice(
        `${response.revoked_count} sessão(ões) de ${target.email} revogada(s).`
      );
      await loadUsers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao revogar sessões");
    } finally {
      setPending(null);
    }
  };

  const openHistory = async (target: FinanceAdminUser) => {
    setHistoryUserId(target.id);
    setHistory(null);
    setHistoryError(null);
    setHistoryLoading(true);
    try {
      const response = await getFinanceUserHistory(target.id);
      setHistory(response);
    } catch (err) {
      setHistoryError(
        err instanceof Error ? err.message : "Erro ao carregar histórico"
      );
    } finally {
      setHistoryLoading(false);
    }
  };

  if (!isAdmin) {
    return (
      <div className="space-y-6">
        <div>
          <h1 className="text-2xl font-bold text-[#1B2A38]">Usuários</h1>
          <p className="mt-1 text-sm text-[#718096]">
            Área administrativa de contas.
          </p>
        </div>
        <Card className="border-red-500/20">
          <div className="flex items-start gap-3">
            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-[#E05265]" />
            <div>
              <h2 className="text-base font-semibold text-[#1B2A38]">
                Acesso restrito a administradores
              </h2>
              <p className="mt-1 text-sm text-[#718096]">
                Seu perfil atual ({user?.role ?? "indefinido"}) não tem permissão
                para listar usuários, alterar permissões, bloquear contas ou
                consultar histórico de acesso.
              </p>
              <Link
                href="/settings/account"
                className="mt-3 inline-block text-sm font-medium text-[#16A36A] hover:text-[#16A36A]/80"
              >
                Ver minha conta
              </Link>
            </div>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-[#1B2A38]">Gerenciar usuários</h1>
          <p className="mt-1 text-sm text-[#718096]">
            Listagem de contas, status de verificação, papéis, bloqueio,
            revogação de sessões e histórico de acesso. Ações auditadas.
          </p>
        </div>
        <Button onClick={() => void loadUsers()} disabled={loading}>
          <RefreshCw className={cn("mr-2 h-4 w-4", loading && "animate-spin")} />
          Atualizar
        </Button>
      </div>

      {error && <FormAlert variant="error">{error}</FormAlert>}
      {notice && <FormAlert variant="success">{notice}</FormAlert>}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          { label: "Total de contas", value: counts.total, icon: Users },
          { label: "Ativas", value: counts.active, icon: ShieldCheck },
          { label: "Aguardando verificação", value: counts.pending, icon: Lock },
          { label: "Bloqueadas", value: counts.blocked, icon: ShieldAlert },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <Card key={item.label} className="p-4">
              <div className="flex items-center justify-between">
                <span className="text-xs text-[#718096]">{item.label}</span>
                <Icon className="h-4 w-4 text-[#94A3B8]" />
              </div>
              <div className="mt-2 text-2xl font-bold text-[#1B2A38]">
                {item.value}
              </div>
            </Card>
          );
        })}
      </div>

      <Card className="p-0">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border/70 p-4">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-[#16A36A]" />
            <h2 className="text-sm font-semibold uppercase tracking-wider text-[#263B4D]">
              Contas cadastradas
            </h2>
            <span className="text-xs text-[#718096]">{filteredUsers.length}</span>
          </div>
          <input
            type="search"
            placeholder="Buscar por nome ou e-mail..."
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            className="w-full rounded-lg border border-border bg-[#F5F7F9] px-3 py-2 text-sm text-[#1B2A38] placeholder:text-[#94A3B8] focus:border-emerald-light focus:outline-none sm:w-72"
          />
        </div>

        {loading ? (
          <Spinner label="Carregando usuários..." />
        ) : filteredUsers.length === 0 ? (
          <p className="p-6 text-sm text-[#718096]">
            Nenhum usuário encontrado para o filtro aplicado.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[980px] text-left text-sm">
              <thead>
                <tr className="border-b border-border/60 text-[10px] uppercase tracking-wider text-[#718096]">
                  <th className="px-4 py-3 font-medium">Usuário</th>
                  <th className="px-4 py-3 font-medium">Permissão</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium">Sessões</th>
                  <th className="px-4 py-3 font-medium">Último login</th>
                  <th className="px-4 py-3 font-medium">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {filteredUsers.map((item) => {
                  const isSelf = item.id === user?.id;
                  const busy = pending?.startsWith(`${item.id}:`);
                  return (
                    <tr
                      key={item.id}
                      className="align-middle transition-colors hover:bg-[#F5F7F9]"
                    >
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <span className="font-medium text-[#1B2A38]">
                            {item.name}
                          </span>
                          {isSelf && (
                            <span className="rounded border border-[#16A36A]/30 bg-[#E8F7F0] px-1.5 py-0.5 text-[9px] uppercase tracking-wider text-[#16A36A]">
                              você
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-xs text-[#718096]">
                          {item.email}
                        </div>
                        {item.failed_login_attempts > 0 && (
                          <div className="mt-1 text-[10px] text-[#9A6700]/80">
                            {item.failed_login_attempts} tentativa(s) de login
                            falha(s)
                            {item.locked_until
                              ? ` · bloqueio temporário até ${formatDate(item.locked_until)}`
                              : ""}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <select
                          aria-label={`Permissão de ${item.email}`}
                          className={selectClass}
                          value={item.role}
                          disabled={busy}
                          onChange={(event) =>
                            void handleRoleChange(
                              item,
                              event.target.value as FinanceRole
                            )
                          }
                        >
                          <option value="admin">admin</option>
                          <option value="operator">operator</option>
                          <option value="viewer">viewer</option>
                        </select>
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={cn(
                            "inline-flex rounded border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider",
                            STATUS_STYLE[item.account_status] ??
                              "border-white/20 bg-[#F5F7F9] text-[#718096]"
                          )}
                        >
                          {STATUS_LABEL[item.account_status] ?? item.account_status}
                        </span>
                        {!item.email_verified_at && (
                          <div className="mt-1 text-[10px] text-[#94A3B8]">
                            E-mail não confirmado
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={cn(
                            "text-xs font-semibold",
                            item.active_sessions > 0
                              ? "text-[#16A36A]"
                              : "text-[#94A3B8]"
                          )}
                        >
                          {item.active_sessions} ativa(s)
                        </span>
                      </td>
                      <td className="px-4 py-3 text-xs text-[#718096]">
                        {formatDate(item.last_login_at)}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1.5">
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={busy}
                            onClick={() => void handleBlockToggle(item)}
                            title={
                              item.is_blocked
                                ? "Desbloquear conta"
                                : "Bloquear conta e revogar sessões"
                            }
                          >
                            {item.is_blocked ? (
                              <>
                                <Unlock className="mr-1.5 h-3.5 w-3.5" />
                                Desbloquear
                              </>
                            ) : (
                              <>
                                <Lock className="mr-1.5 h-3.5 w-3.5" />
                                Bloquear
                              </>
                            )}
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={busy || item.active_sessions === 0}
                            onClick={() => void handleRevokeSessions(item)}
                            title="Revogar todas as sessões"
                          >
                            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
                            Sessões
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={busy}
                            onClick={() => void openHistory(item)}
                            title="Histórico de acesso"
                          >
                            <History className="mr-1.5 h-3.5 w-3.5" />
                            Histórico
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <p className="text-xs text-[#94A3B8]">
        Ações administrativas são registradas em auditoria com ator, data e IP.
        Senhas, códigos e tokens nunca são exibidos.
      </p>

      {historyUserId && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#F5F7F9]/75 p-4 backdrop-blur-sm"
          role="dialog"
          aria-modal="true"
          aria-label="Histórico de acesso"
        >
          <Card className="max-h-[85vh] w-full max-w-2xl overflow-hidden p-0">
            <div className="flex items-center justify-between border-b border-border/70 p-4">
              <div>
                <h2 className="text-sm font-semibold uppercase tracking-wider text-[#1B2A38]">
                  Histórico de acesso
                </h2>
                {history && (
                  <p className="mt-0.5 text-xs text-[#718096]">{history.email}</p>
                )}
              </div>
              <button
                type="button"
                aria-label="Fechar histórico"
                onClick={() => {
                  setHistoryUserId(null);
                  setHistory(null);
                  setHistoryError(null);
                }}
                className="inline-flex h-8 w-8 items-center justify-center rounded-md text-[#718096] hover:bg-[#EAF0F3] hover:text-[#1B2A38]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="max-h-[65vh] overflow-y-auto p-4">
              {historyLoading ? (
                <Spinner label="Carregando histórico..." />
              ) : historyError ? (
                <FormAlert variant="error">{historyError}</FormAlert>
              ) : !history || history.events.length === 0 ? (
                <p className="text-sm text-[#718096]">
                  Nenhum evento de acesso registrado para este usuário.
                </p>
              ) : (
                <ul className="space-y-2">
                  {history.events.map((event) => (
                    <li
                      key={event.id}
                      className="rounded-lg border border-border/60 bg-[#F5F7F9] p-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium text-[#1B2A38]">
                          {ACTION_LABEL[event.action] ?? event.action}
                        </span>
                        <span className="text-[11px] text-[#718096]">
                          {formatDate(event.created_at)}
                        </span>
                      </div>
                      <details className="mt-1">
                        <summary className="cursor-pointer text-[10px] uppercase tracking-wider text-[#94A3B8] hover:text-[#718096]">
                          Detalhes técnicos
                        </summary>
                        <div className="mt-2 space-y-1 text-[11px] text-[#718096]">
                          <p>
                            Ação: <span className="text-[#263B4D]">{event.action}</span>
                          </p>
                          <p>
                            IP:{" "}
                            <span className="text-[#263B4D]">
                              {event.ip_address ?? "—"}
                            </span>
                          </p>
                          {event.user_agent && (
                            <p className="break-all">
                              User-Agent:{" "}
                              <span className="text-[#263B4D]">
                                {event.user_agent}
                              </span>
                            </p>
                          )}
                          {event.metadata && (
                            <pre className="mt-1 overflow-x-auto whitespace-pre-wrap break-words rounded bg-[#F5F7F9] p-2 font-mono text-[10px] text-[#718096]">
                              {JSON.stringify(event.metadata, null, 2)}
                            </pre>
                          )}
                        </div>
                      </details>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
