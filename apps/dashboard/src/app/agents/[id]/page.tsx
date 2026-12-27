"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, RefreshCw, Save } from "lucide-react";
import {
  getAgentById,
  listAgentHistory,
  listAgentInstructionVersions,
  listAgentTasks,
  listMemories,
  updateAgentInstructions,
  setAgentStatusAction,
  type Agent,
  type AgentHistoryEntry,
  type AgentInstructionVersion,
  type MemoryEntry,
  type Task,
} from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

export default function AgentProfilePage() {
  const params = useParams();
  const id = typeof params?.id === "string" ? params.id : "";
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";

  const [agent, setAgent] = useState<Agent | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [history, setHistory] = useState<AgentHistoryEntry[]>([]);
  const [versions, setVersions] = useState<AgentInstructionVersion[]>([]);
  const [memories, setMemories] = useState<MemoryEntry[]>([]);
  const [instructions, setInstructions] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const agentData = await getAgentById(id);
      setAgent(agentData);
      setInstructions(agentData.instructions);
      const [t, h, v, m] = await Promise.all([
        listAgentTasks(id),
        listAgentHistory(id),
        listAgentInstructionVersions(id),
        listMemories(id).catch(() => [] as MemoryEntry[]),
      ]);
      setTasks(t);
      setHistory(h);
      setVersions(v);
      setMemories(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar agente");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleSaveInstructions = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!instructions.trim()) return;
    setSaving(true);
    setError(null);
    try {
      await updateAgentInstructions(id, instructions);
      setSuccess("Instruções atualizadas (nova versão registrada)");
      setTimeout(() => setSuccess(null), 4000);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao salvar instruções");
    } finally {
      setSaving(false);
    }
  };

  const handleStatus = async (action: "pause" | "activate" | "disable") => {
    setError(null);
    try {
      await setAgentStatusAction(id, action);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao alterar status");
    }
  };

  if (loading && !agent) {
    return (
      <div className="flex items-center justify-center py-20 text-white/60">
        Carregando perfil...
      </div>
    );
  }

  if (error && !agent) {
    return (
      <div className="space-y-4">
        <Link href="/agents" className="text-sm text-emerald-light">
          ← Voltar para Agentes
        </Link>
        <div className="rounded-lg border border-red-500/30 bg-red-500/5 p-4">
          <p className="text-sm text-red-400">{error}</p>
        </div>
      </div>
    );
  }

  if (!agent) return null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <Link
            href="/agents"
            className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-surface-elevated text-white/70 hover:text-emerald-light"
            aria-label="Voltar"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <h1 className="text-2xl font-bold text-white">{agent.name}</h1>
            <p className="text-white/60 text-sm">
              {agent.role} · {agent.title} · {agent.department} · nível {agent.level}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button onClick={() => void refresh()} disabled={loading}>
            <RefreshCw className="w-4 h-4 mr-2" />
            Atualizar
          </Button>
          {isAdmin && (
            <>
              <Button
                variant="ghost"
                onClick={() => void handleStatus("activate")}
              >
                Ativar
              </Button>
              <Button
                variant="ghost"
                onClick={() => void handleStatus("pause")}
              >
                Pausar
              </Button>
              <Button
                variant="ghost"
                onClick={() => void handleStatus("disable")}
              >
                Desativar
              </Button>
            </>
          )}
        </div>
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

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-4">
            Identidade
          </h2>
          <dl className="grid gap-3 md:grid-cols-2 text-sm">
            <div>
              <dt className="text-xs text-white/50">ID</dt>
              <dd className="text-white/90 font-mono">{agent.id}</dd>
            </div>
            <div>
              <dt className="text-xs text-white/50">Status</dt>
              <dd className="text-emerald-light">{agent.status}</dd>
            </div>
            <div>
              <dt className="text-xs text-white/50">Superior</dt>
              <dd className="text-white/90 font-mono">
                {agent.reportsTo ?? "Proprietário (nível 0)"}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-white/50">Criado em</dt>
              <dd className="text-white/70 text-xs">
                {new Date(agent.createdAt).toLocaleString("pt-BR")}
              </dd>
            </div>
          </dl>
          {agent.description && (
            <p className="mt-4 text-sm text-white/70">{agent.description}</p>
          )}
          {agent.objective && (
            <div className="mt-4">
              <h3 className="text-xs text-white/50 uppercase tracking-wider">Objetivo</h3>
              <p className="text-sm text-white/80 mt-1">{agent.objective}</p>
            </div>
          )}
          {agent.responsibilities.length > 0 && (
            <div className="mt-4">
              <h3 className="text-xs text-white/50 uppercase tracking-wider">
                Responsabilidades
              </h3>
              <ul className="mt-2 space-y-1 text-sm text-white/80 list-disc list-inside">
                {agent.responsibilities.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        <div className="space-y-4">
          <Card>
            <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
              Modelo e limites
            </h2>
            <div className="space-y-1 text-sm text-white/80">
              <div>
                <span className="text-white/50">Modelo:</span>{" "}
                <span className="font-mono text-xs">{agent.model.model}</span>
              </div>
              <div>
                <span className="text-white/50">Effort:</span>{" "}
                {agent.model.effort ?? "padrão"}
              </div>
              <div>
                <span className="text-white/50">Max turns:</span>{" "}
                {agent.limits.maxTurns ?? "—"}
              </div>
              <div>
                <span className="text-white/50">Timeout:</span>{" "}
                {agent.limits.timeoutMs
                  ? `${Math.round(agent.limits.timeoutMs / 1000)}s`
                  : "—"}
              </div>
              <div>
                <span className="text-white/50">Max attempts:</span>{" "}
                {agent.limits.maxAttempts ?? "—"}
              </div>
            </div>
          </Card>
          <Card>
            <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
              Permissões
            </h2>
            <div className="space-y-2">
              <div>
                <span className="text-xs text-white/50 uppercase tracking-wider">
                  Ferramentas
                </span>
                <div className="mt-1 flex flex-wrap gap-1">
                  {agent.allowedTools.length === 0 ? (
                    <span className="text-xs text-white/40">nenhuma</span>
                  ) : (
                    agent.allowedTools.map((t) => (
                      <span
                        key={t}
                        className="rounded bg-emerald-dark/10 px-2 py-0.5 text-[10px] text-emerald-light font-mono"
                      >
                        {t}
                      </span>
                    ))
                  )}
                </div>
              </div>
              <div>
                <span className="text-xs text-white/50 uppercase tracking-wider">
                  Escopos de memória
                </span>
                <div className="mt-1 flex flex-wrap gap-1">
                  {agent.memoryScopes.map((s) => (
                    <span
                      key={s}
                      className="rounded bg-white/10 px-2 py-0.5 text-[10px] text-white/70"
                    >
                      {s}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </Card>
        </div>
      </div>

      <Card>
        <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
          Instruções permanentes (versão {agent.instructionsVersion})
        </h2>
        {isAdmin ? (
          <form onSubmit={handleSaveInstructions} className="space-y-3">
            <textarea
              rows={5}
              className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-sm text-white focus:outline-none focus:border-emerald-dark"
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
            />
            <Button
              type="submit"
              variant="emerald"
              disabled={saving || !instructions.trim()}
            >
              <Save className="w-4 h-4 mr-2" />
              {saving ? "Salvando..." : "Salvar nova versão"}
            </Button>
          </form>
        ) : (
          <pre className="whitespace-pre-wrap text-sm text-white/80">
            {agent.instructions}
          </pre>
        )}
        {versions.length > 0 && (
          <div className="mt-4 border-t border-border/50 pt-3">
            <h3 className="text-xs text-white/50 uppercase tracking-wider mb-2">
              Histórico de versões
            </h3>
            <ul className="space-y-2 text-xs text-white/60">
              {versions.map((v) => (
                <li key={v.id} className="flex items-center justify-between gap-2">
                  <span>
                    v{v.version} · {v.createdBy}
                  </span>
                  <span className="font-mono">
                    {new Date(v.createdAt).toLocaleString("pt-BR")}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
            Tarefas ({tasks.length})
          </h2>
          {tasks.length === 0 ? (
            <p className="text-sm text-white/40">Nenhuma tarefa atribuída.</p>
          ) : (
            <ul className="space-y-2">
              {tasks.slice(0, 8).map((t) => (
                <li
                  key={t.id}
                  className="flex items-center justify-between gap-2 rounded bg-black/40 p-2 text-xs"
                >
                  <div>
                    <div className="text-white/90">{t.title}</div>
                    <div className="text-white/40 font-mono">{t.id}</div>
                  </div>
                  <span
                    className={cn(
                      "rounded px-2 py-0.5 text-[10px] uppercase",
                      t.status === "completed"
                        ? "bg-emerald-dark/10 text-emerald-light"
                        : t.status === "failed"
                          ? "bg-red-500/10 text-red-400"
                          : "bg-white/10 text-white/60"
                    )}
                  >
                    {t.status}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
            Memória ({memories.length})
          </h2>
          {memories.length === 0 ? (
            <p className="text-sm text-white/40">Nenhuma memória registrada.</p>
          ) : (
            <ul className="space-y-2">
              {memories.slice(0, 6).map((m) => (
                <li key={m.id} className="rounded bg-black/40 p-2 text-xs">
                  <div className="text-white/80">{m.content}</div>
                  <div className="text-white/40 mt-1">
                    escopo: {m.scope ?? "individual"}
                    {m.source ? ` · fonte: ${m.source}` : ""}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card>
        <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-3">
          Histórico ({history.length})
        </h2>
        {history.length === 0 ? (
          <p className="text-sm text-white/40">Sem eventos registrados.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-border">
                  <th className="pb-2 text-white/50 uppercase">Data</th>
                  <th className="pb-2 text-white/50 uppercase">Ação</th>
                  <th className="pb-2 text-white/50 uppercase">Ator</th>
                </tr>
              </thead>
              <tbody>
                {history.slice(0, 30).map((h) => (
                  <tr key={h.id} className="border-b border-border/40">
                    <td className="py-2 text-white/50 font-mono">
                      {new Date(h.createdAt).toLocaleString("pt-BR")}
                    </td>
                    <td className="py-2 text-white/80">{h.action}</td>
                    <td className="py-2 text-white/60">{h.actor}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
