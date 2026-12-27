"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, Send, GitBranch } from "lucide-react";
import {
  listTasks,
  listAgents,
  createOrder,
  type Task,
  type Agent,
  type OrderResult,
} from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

const STATUS_STYLE: Record<string, string> = {
  pending: "bg-white/10 text-white/50",
  running: "bg-blue-500/10 text-blue-400",
  completed: "bg-emerald-dark/10 text-emerald-light",
  failed: "bg-red-500/10 text-red-400",
  blocked: "bg-amber-500/10 text-amber-400",
  cancelled: "bg-white/10 text-white/30",
};

export default function DelegationsPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";

  const [tasks, setTasks] = useState<Task[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [orderRequest, setOrderRequest] = useState("");
  const [runningOrder, setRunningOrder] = useState(false);
  const [orderResult, setOrderResult] = useState<OrderResult | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [t, a] = await Promise.all([listTasks(), listAgents()]);
      setTasks(t);
      setAgents(a);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar delegações");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!orderRequest.trim()) return;
    setRunningOrder(true);
    setError(null);
    setOrderResult(null);
    try {
      const result = await createOrder({ request: orderRequest.trim() });
      setOrderResult(result);
      setOrderRequest("");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao processar ordem");
    } finally {
      setRunningOrder(false);
    }
  };

  const agentName = (id: string | null) =>
    id ? (agents.find((a) => a.id === id)?.role ?? id) : "—";

  const sortedTasks = [...tasks].sort((a, b) =>
    a.rootId === b.rootId
      ? a.depth - b.depth || a.createdAt.localeCompare(b.createdAt)
      : a.createdAt.localeCompare(b.createdAt)
  );

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Delegações</h1>
          <p className="text-white/60 text-sm">
            Solicitações, responsáveis, subtarefas e resultados. Dados reais da API.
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

      {isAdmin && (
        <Card>
          <div className="flex items-center gap-2 mb-3">
            <Send className="w-5 h-5 text-emerald-light" />
            <h2 className="text-sm font-semibold text-white">
              Emitir ordem do proprietário
            </h2>
          </div>
          <p className="text-xs text-white/50 mb-3">
            O Chief of Staff planeja, delega aos gerentes, os especialistas atuam
            sob demanda, o QA revisa e o Chief consolida o relatório final.
          </p>
          <form onSubmit={handleOrder} className="space-y-3">
            <textarea
              rows={3}
              className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-dark"
              value={orderRequest}
              onChange={(e) => setOrderRequest(e.target.value)}
              placeholder="Ex.: Pesquise as principais tendências de inteligência artificial para empresas e prepare um relatório."
              disabled={runningOrder}
            />
            <Button
              type="submit"
              variant="emerald"
              disabled={runningOrder || !orderRequest.trim()}
            >
              <Send className="w-4 h-4 mr-2" />
              {runningOrder ? "Executando agentes..." : "Emitir ordem"}
            </Button>
            {runningOrder && (
              <p className="text-xs text-white/50">
                Aguarde: cada agente é executado via Command Code headless.
              </p>
            )}
          </form>
        </Card>
      )}

      {orderResult && (
        <Card>
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-white">
              Relatório final da ordem
            </h2>
            <span className="text-[10px] uppercase tracking-wider rounded px-2 py-1 bg-emerald-dark/10 text-emerald-light">
              QA: {orderResult.verdict}
            </span>
          </div>
          <div className="rounded-lg border border-border/50 bg-black/40 p-4">
            <pre className="whitespace-pre-wrap text-sm text-white/85">
              {orderResult.report}
            </pre>
          </div>
          <p className="mt-2 text-xs text-white/40">
            Ordem {orderResult.orderId} · {orderResult.tasks.length} tarefas registradas
          </p>
        </Card>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left border-collapse">
          <thead>
            <tr className="border-b border-border">
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">
                Tarefa / Delegação
              </th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">
                Solicitante
              </th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">
                Responsável
              </th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">
                Prioridade
              </th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">
                Status
              </th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">
                Resultado
              </th>
            </tr>
          </thead>
          <tbody>
            {sortedTasks.length === 0 ? (
              <tr>
                <td colSpan={6} className="text-center py-8 text-white/50">
                  Nenhuma tarefa/delegação registrada.
                </td>
              </tr>
            ) : (
              sortedTasks.slice(0, 80).map((t) => (
                <tr
                  key={t.id}
                  className="border-b border-border/50 hover:bg-surface-elevated/50 transition-colors"
                >
                  <td className="p-3">
                    <Link
                      href={`/tasks/${encodeURIComponent(t.id)}`}
                      className="text-white font-medium hover:text-emerald-light"
                      style={{ marginLeft: `${Math.min(t.depth, 4) * 16}px` }}
                    >
                      {t.depth > 0 ? "↳ " : ""}
                      {t.title}
                    </Link>
                    <div className="text-[10px] text-white/40 font-mono">
                      {t.id} · profundidade {t.depth}
                      {t.parentId ? ` · pai ${t.parentId}` : ""}
                    </div>
                  </td>
                  <td className="p-3 text-white/70 text-xs">{t.requestedBy}</td>
                  <td className="p-3 text-white/80 text-xs">
                    {agentName(t.agentId)}
                    <span className="block font-mono text-[10px] text-white/40">
                      {t.agentId ?? "—"}
                    </span>
                  </td>
                  <td className="p-3 text-white/60 text-xs uppercase">{t.priority}</td>
                  <td className="p-3">
                    <span
                      className={cn(
                        "text-[10px] uppercase tracking-wider font-semibold px-2 py-1 rounded",
                        STATUS_STYLE[t.status] ?? "bg-white/10 text-white/50"
                      )}
                    >
                      {t.status}
                    </span>
                    {t.error && (
                      <div className="mt-1 max-w-xs text-[10px] text-red-400 break-words">
                        {t.error}
                      </div>
                    )}
                  </td>
                  <td className="p-3 text-white/60 text-xs">
                    {t.result ? (
                      <span
                        className="block max-w-md truncate"
                        title={t.result}
                      >
                        {t.result}
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="flex items-center gap-2 text-xs text-white/40">
        <GitBranch className="w-3 h-3" />
        Hierarquia: Proprietário → Chief of Staff → gerentes → especialistas sob demanda.
      </div>
    </div>
  );
}
