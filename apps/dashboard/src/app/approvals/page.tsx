"use client";

import { useCallback, useEffect, useState } from "react";
import { ShieldCheck, RefreshCw, Check, X, Send } from "lucide-react";
import {
  listApprovals,
  createApprovalRequest,
  decideApproval,
  type Approval,
} from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

const STATUS_STYLE: Record<string, string> = {
  pending: "bg-amber-500/10 text-amber-400",
  approved: "bg-emerald-dark/10 text-emerald-light",
  rejected: "bg-red-500/10 text-red-400",
};

export default function ApprovalsPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const canRequest = user?.role === "admin" || user?.role === "operator";

  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [action, setAction] = useState("shell.exec");
  const [reason, setReason] = useState("");

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setApprovals(await listApprovals());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar approvals");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!action.trim() || !reason.trim()) return;
    setError(null);
    try {
      await createApprovalRequest({ action: action.trim(), reason: reason.trim() });
      setReason("");
      setSuccess("Solicitação de aprovação registrada");
      setTimeout(() => setSuccess(null), 4000);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao solicitar aprovação");
    }
  };

  const handleDecide = async (id: string, decision: "approved" | "rejected") => {
    setError(null);
    try {
      await decideApproval(id, decision);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao decidir approval");
    }
  };

  const pending = approvals.filter((a) => a.status === "pending").length;
  const approved = approvals.filter((a) => a.status === "approved").length;
  const rejected = approvals.filter((a) => a.status === "rejected").length;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Aprovações</h1>
          <p className="text-white/60 text-sm">
            Ações classificadas como VERMELHAS exigem autorização explícita do proprietário.
          </p>
        </div>
        <Button onClick={() => void refresh()} disabled={loading}>
          <RefreshCw className="w-4 h-4 mr-2" />
          Atualizar
        </Button>
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/30 bg-red-500/5 p-4">
          <p className="text-sm text-red-400">{error}</p>
        </div>
      )}
      {success && (
        <div className="rounded-lg border border-emerald-dark/30 bg-emerald-dark/5 p-4">
          <p className="text-sm text-emerald-light">{success}</p>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <ShieldCheck className="w-6 h-6 text-emerald-light mb-3" />
          <span className="text-xs text-white/50 uppercase tracking-wider">Pendentes</span>
          <div className="mt-1 text-3xl font-bold text-white">{pending}</div>
        </Card>
        <Card>
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Aprovadas
          </span>
          <div className="mt-1 text-3xl font-bold text-emerald-light">{approved}</div>
        </Card>
        <Card>
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Rejeitadas
          </span>
          <div className="mt-1 text-3xl font-bold text-red-400">{rejected}</div>
        </Card>
      </div>

      {canRequest && (
        <Card>
          <div className="flex items-center gap-2 mb-3">
            <Send className="w-5 h-5 text-emerald-light" />
            <h2 className="text-sm font-semibold text-white">
              Solicitar autorização
            </h2>
          </div>
          <form onSubmit={handleRequest} className="grid gap-3 md:grid-cols-3">
            <div className="space-y-2">
              <label className="text-xs text-white/50 uppercase tracking-wider">
                Ação
              </label>
              <input
                className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-dark"
                value={action}
                onChange={(e) => setAction(e.target.value)}
                placeholder="ex. shell.exec, secret.access"
              />
            </div>
            <div className="space-y-2 md:col-span-2">
              <label className="text-xs text-white/50 uppercase tracking-wider">
                Justificativa
              </label>
              <input
                className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-dark"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Descreva a necessidade da ação sensível"
              />
            </div>
            <div className="md:col-span-3">
              <Button type="submit" variant="emerald" disabled={!action || !reason}>
                Solicitar aprovação
              </Button>
            </div>
          </form>
          <p className="mt-2 text-[11px] text-white/40">
            Ações VERDES são recusadas (não requerem aprovação). Ações AMARELAS/VEMELHAS são registradas.
          </p>
        </Card>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left border-collapse">
          <thead>
            <tr className="border-b border-border">
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Ação</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Justificativa</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Solicitante</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Status</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Decisão</th>
              {isAdmin && (
                <th className="pb-3 text-right text-white/50 uppercase tracking-wider text-xs">
                  Ações
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {approvals.length === 0 ? (
              <tr>
                <td colSpan={isAdmin ? 6 : 5} className="text-center py-8 text-white/50">
                  Nenhuma solicitação de aprovação registrada.
                </td>
              </tr>
            ) : (
              approvals.map((a) => (
                <tr
                  key={a.id}
                  className="border-b border-border/50 hover:bg-surface-elevated/50 transition-colors"
                >
                  <td className="p-3 text-white text-xs font-mono">{a.action}</td>
                  <td className="p-3 text-white/80 text-xs">{a.reason}</td>
                  <td className="p-3 text-white/70 text-xs">{a.requestedBy}</td>
                  <td className="p-3">
                    <span
                      className={cn(
                        "text-[10px] uppercase tracking-wider font-semibold px-2 py-1 rounded",
                        STATUS_STYLE[a.status]
                      )}
                    >
                      {a.status}
                    </span>
                  </td>
                  <td className="p-3 text-white/60 text-xs">
                    {a.decidedBy ? `${a.decidedBy}${a.decisionNote ? ` — ${a.decisionNote}` : ""}` : "—"}
                  </td>
                  {isAdmin && (
                    <td className="p-3 text-right">
                      {a.status === "pending" ? (
                        <div className="inline-flex gap-2">
                          <Button
                            size="sm"
                            variant="emerald"
                            onClick={() => void handleDecide(a.id, "approved")}
                          >
                            <Check className="w-3 h-3" />
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => void handleDecide(a.id, "rejected")}
                          >
                            <X className="w-3 h-3 text-red-400" />
                          </Button>
                        </div>
                      ) : (
                        <span className="text-[10px] text-white/40">decidido</span>
                      )}
                    </td>
                  )}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
