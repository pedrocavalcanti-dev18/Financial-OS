"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, RefreshCw } from "lucide-react";
import {
  getTask,
  getTaskTree,
  listTaskExecutions,
  listTaskHistory,
  listTaskMessages,
  listAgents,
  type Task,
  type TaskTreeNode,
  type TaskExecution,
  type TaskHistoryEntry,
  type TaskMessage,
  type Agent,
} from "@/lib/api";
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

function fmt(value?: string | null): string {
  if (!value) return "—";
  return new Date(value).toLocaleString("pt-BR");
}

function TreeList({
  node,
  agents,
  depth,
}: {
  node: TaskTreeNode;
  agents: Agent[];
  depth: number;
}) {
  const agentLabel =
    agents.find((a) => a.id === node.task.agentId)?.role ?? node.task.agentId ?? "—";
  return (
    <div className={depth > 0 ? "ml-5 border-l border-border/60 pl-3" : ""}>
      <Link
        href={`/tasks/${encodeURIComponent(node.task.id)}`}
        className="flex items-center justify-between gap-2 rounded border border-border/40 bg-black/30 px-2 py-1.5 text-xs hover:border-emerald-dark/60"
      >
        <span className="text-white/80">
          {node.task.title} <span className="text-white/40">· {agentLabel}</span>
        </span>
        <span
          className={cn(
            "rounded px-2 py-0.5 text-[10px] uppercase",
            STATUS_STYLE[node.task.status] ?? "bg-white/10 text-white/50"
          )}
        >
          {node.task.status}
        </span>
      </Link>
      {node.children.length > 0 && (
        <div className="mt-1.5 space-y-1.5">
          {node.children.map((child) => (
            <TreeList key={child.task.id} node={child} agents={agents} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  );
}

export default function TaskDetailPage() {
  const params = useParams();
  const id = typeof params?.id === "string" ? params.id : "";

  const [task, setTask] = useState<Task | null>(null);
  const [tree, setTree] = useState<TaskTreeNode | null>(null);
  const [executions, setExecutions] = useState<TaskExecution[]>([]);
  const [history, setHistory] = useState<TaskHistoryEntry[]>([]);
  const [messages, setMessages] = useState<TaskMessage[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const [t, tr, ex, hi, ms, ag] = await Promise.all([
        getTask(id),
        getTaskTree(id).catch(() => null),
        listTaskExecutions(id),
        listTaskHistory(id),
        listTaskMessages(id),
        listAgents().catch(() => [] as Agent[]),
      ]);
      setTask(t);
      setTree(tr);
      setExecutions(ex);
      setHistory(hi);
      setMessages(ms);
      setAgents(ag);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar tarefa");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  if (loading && !task) {
    return (
      <div className="flex items-center justify-center py-20 text-white/60">
        Carregando tarefa...
      </div>
    );
  }

  if (!task) {
    return (
      <div className="space-y-4">
        <Link href="/delegations" className="text-sm text-emerald-light">
          ← Voltar para Delegações
        </Link>
        <div className="rounded-lg border border-red-500/30 bg-red-500/5 p-4">
          <p className="text-sm text-red-400">{error ?? "Tarefa não encontrada"}</p>
        </div>
      </div>
    );
  }

  const agentName = (agentId: string | null) =>
    agentId
      ? `${agents.find((a) => a.id === agentId)?.role ?? agentId} (${agentId})`
      : "—";

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link
            href="/delegations"
            className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-surface-elevated text-white/70 hover:text-emerald-light"
            aria-label="Voltar"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <h1 className="text-2xl font-bold text-white">{task.title}</h1>
            <p className="text-white/50 text-xs font-mono">
              {task.id} · profundidade {task.depth} · prioridade {task.priority}
            </p>
          </div>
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

      <Card>
        <div className="grid gap-3 md:grid-cols-3 text-sm">
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Status</div>
            <span
              className={cn(
                "mt-1 inline-block rounded px-2 py-1 text-[10px] uppercase",
                STATUS_STYLE[task.status] ?? "bg-white/10 text-white/50"
              )}
            >
              {task.status}
            </span>
          </div>
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Agente responsável</div>
            <div className="text-white/90 mt-1">{agentName(task.agentId)}</div>
          </div>
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Agente solicitante</div>
            <div className="text-white/90 mt-1">{task.requestedBy}</div>
          </div>
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Pai / Raiz</div>
            <div className="text-white/70 mt-1 font-mono text-xs">
              {task.parentId ?? "—"} / {task.rootId ?? task.id}
            </div>
          </div>
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Dependências</div>
            <div className="text-white/70 mt-1 font-mono text-xs">
              {task.dependencies.length ? task.dependencies.join(", ") : "—"}
            </div>
          </div>
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Tentativas</div>
            <div className="text-white/70 mt-1">
              {task.attempts}/{task.maxAttempts}
            </div>
          </div>
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Criada em</div>
            <div className="text-white/70 mt-1 text-xs">{fmt(task.createdAt)}</div>
          </div>
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Atualizada em</div>
            <div className="text-white/70 mt-1 text-xs">{fmt(task.updatedAt)}</div>
          </div>
          <div>
            <div className="text-xs text-white/50 uppercase tracking-wider">Evidências</div>
            <div className="text-white/70 mt-1">{task.evidence?.length ?? 0}</div>
          </div>
        </div>

        {task.description && (
          <div className="mt-4 border-t border-border/40 pt-3">
            <div className="text-xs text-white/50 uppercase tracking-wider">Descrição</div>
            <p className="mt-1 whitespace-pre-wrap text-sm text-white/80">{task.description}</p>
          </div>
        )}
        {task.result && (
          <div className="mt-4 border-t border-border/40 pt-3">
            <div className="text-xs text-white/50 uppercase tracking-wider">Resultado</div>
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded bg-black/40 p-3 text-xs text-white/80">
              {task.result}
            </pre>
          </div>
        )}
        {task.error && (
          <div className="mt-4 rounded-lg border border-red-500/30 bg-red-500/5 p-3">
            <div className="text-xs text-red-400 uppercase tracking-wider">Erro / bloqueio</div>
            <p className="mt-1 whitespace-pre-wrap text-sm text-red-400">{task.error}</p>
          </div>
        )}
      </Card>

      <Card>
        <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
          Execuções ({executions.length})
        </h2>
        {executions.length === 0 ? (
          <p className="text-sm text-white/40">Nenhum registro de execução.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-border">
                  <th className="pb-2 text-white/50 uppercase">ID execução</th>
                  <th className="pb-2 text-white/50 uppercase">Responsável</th>
                  <th className="pb-2 text-white/50 uppercase">Solicitante</th>
                  <th className="pb-2 text-white/50 uppercase">Início / Fim</th>
                  <th className="pb-2 text-white/50 uppercase">Status</th>
                  <th className="pb-2 text-white/50 uppercase">Adapter / Sessão</th>
                  <th className="pb-2 text-white/50 uppercase">Duração</th>
                  <th className="pb-2 text-white/50 uppercase">Resultado / Erro</th>
                  <th className="pb-2 text-white/50 uppercase">Evidências</th>
                </tr>
              </thead>
              <tbody>
                {executions.map((ex) => (
                  <tr key={ex.id} className="border-b border-border/40 align-top">
                    <td className="py-2 text-white/60 font-mono">{ex.id}</td>
                    <td className="py-2 text-white/80">{ex.agentId ?? "—"}</td>
                    <td className="py-2 text-white/80">{ex.requestedBy}</td>
                    <td className="py-2 text-white/50 font-mono whitespace-nowrap">
                      {fmt(ex.startedAt)}
                      <br />
                      {fmt(ex.completedAt)}
                    </td>
                    <td className="py-2">
                      <span
                        className={cn(
                          "rounded px-1.5 py-0.5 text-[10px] uppercase",
                          STATUS_STYLE[ex.status] ?? "bg-white/10 text-white/50"
                        )}
                      >
                        {ex.status}
                      </span>
                    </td>
                    <td className="py-2 text-white/60 font-mono">
                      {ex.adapter ?? "—"}
                      <br />
                      {ex.sessionId ?? "—"}
                    </td>
                    <td className="py-2 text-white/60 font-mono">
                      {ex.durationMs !== undefined ? `${ex.durationMs}ms` : "—"}
                    </td>
                    <td className="py-2 text-white/70 max-w-xs">
                      {ex.error ? (
                        <span className="text-red-400">{ex.error}</span>
                      ) : ex.result ? (
                        <span className="block truncate" title={ex.result}>
                          {ex.result}
                        </span>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="py-2 text-white/60">
                      {ex.evidence?.length
                        ? ex.evidence
                            .map((e) => String(e.toolName ?? e.type ?? "evidência"))
                            .join(", ")
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {tree && tree.children.length > 0 && (
        <Card>
          <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
            Tarefas filhas / subtarefas
          </h2>
          <TreeList node={tree} agents={agents} depth={0} />
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
            Mensagens ({messages.length})
          </h2>
          {messages.length === 0 ? (
            <p className="text-sm text-white/40">Nenhuma mensagem nesta tarefa.</p>
          ) : (
            <ul className="space-y-2">
              {messages.map((m) => (
                <li key={m.id} className="rounded bg-black/40 p-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2 text-white/50">
                    <span className="uppercase text-emerald-light">{m.type}</span>
                    <span>
                      {m.fromAgentId} → {m.toAgentId}
                    </span>
                    <span className="ml-auto font-mono">{fmt(m.createdAt)}</span>
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-white/80">{m.content}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
            Histórico ({history.length})
          </h2>
          {history.length === 0 ? (
            <p className="text-sm text-white/40">Sem eventos registrados.</p>
          ) : (
            <ul className="space-y-1.5 text-xs">
              {history.map((h) => (
                <li key={h.id} className="flex items-center justify-between gap-2 rounded bg-black/30 px-2 py-1">
                  <span className="text-white/80">{h.event}</span>
                  <span className="text-white/40">{h.actor}</span>
                  <span className="text-white/40 font-mono">{fmt(h.createdAt)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
