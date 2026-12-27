"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  RefreshCw,
  UserPlus,
  Eye,
  Pause,
  Play,
  Power,
  Bot,
} from "lucide-react";
import {
  listAgents,
  listTasks,
  createAgent,
  setAgentStatusAction,
  type Agent,
  type AgentStatus,
  type Task,
} from "@/lib/api";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

const STATUS_STYLE: Record<AgentStatus, string> = {
  CREATED: "bg-white/10 text-white/60",
  IDLE: "bg-emerald-dark/10 text-emerald-light",
  WORKING: "bg-blue-500/10 text-blue-400",
  WAITING: "bg-amber-500/10 text-amber-400",
  REVIEW: "bg-purple-500/10 text-purple-300",
  PAUSED: "bg-white/10 text-white/50",
  ERROR: "bg-red-500/10 text-red-400",
  DISABLED: "bg-white/5 text-white/30",
};

function formatDate(value: string): string {
  return new Date(value).toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export default function AgentsPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const canManage = user?.role === "admin" || user?.role === "operator";

  const [agents, setAgents] = useState<Agent[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const [form, setForm] = useState({
    id: "",
    name: "",
    role: "",
    department: "",
    reportsTo: "",
    objective: "",
    instructions: "",
    allowedTools: "",
  });

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [a, t] = await Promise.all([listAgents(), listTasks()]);
      setAgents(a);
      setTasks(t);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar agentes");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.name || !form.role || !form.department) return;
    setCreating(true);
    setError(null);
    try {
      const agent = await createAgent({
        ...(form.id.trim() ? { id: form.id.trim() } : {}),
        name: form.name.trim(),
        role: form.role.trim(),
        department: form.department.trim(),
        ...(form.reportsTo ? { reportsTo: form.reportsTo } : {}),
        ...(form.objective ? { objective: form.objective } : {}),
        ...(form.instructions ? { instructions: form.instructions } : {}),
        allowedTools: form.allowedTools
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setSuccess(`Agente "${agent.name}" criado (${agent.id})`);
      setTimeout(() => setSuccess(null), 4000);
      setForm({
        id: "",
        name: "",
        role: "",
        department: "",
        reportsTo: "",
        objective: "",
        instructions: "",
        allowedTools: "",
      });
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao criar agente");
    } finally {
      setCreating(false);
    }
  };

  const handleStatus = async (
    id: string,
    action: "pause" | "activate" | "disable"
  ) => {
    setError(null);
    try {
      await setAgentStatusAction(id, action);
      setSuccess(`Status atualizado (${action})`);
      setTimeout(() => setSuccess(null), 3000);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao alterar status");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Agentes</h1>
          <p className="text-white/60 text-sm">
            Registro central, hierarquia e administração dos agentes. Dados reais da API.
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

      {isAdmin && (
        <Card>
          <div className="flex items-center gap-2 mb-4">
            <UserPlus className="w-5 h-5 text-emerald-light" />
            <h3 className="text-sm font-semibold text-white">
              Criar agente (administração)
            </h3>
          </div>
          <form onSubmit={handleCreate} className="space-y-4">
            <div className="grid gap-4 md:grid-cols-3">
              <div className="space-y-2">
                <label className="text-xs text-white/50 uppercase tracking-wider">
                  ID (opcional)
                </label>
                <input
                  className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                  value={form.id}
                  onChange={(e) => setForm({ ...form, id: e.target.value })}
                  placeholder="ex. legal-specialist"
                />
              </div>
              <div className="space-y-2">
                <label className="text-xs text-white/50 uppercase tracking-wider">
                  Nome
                </label>
                <input
                  required
                  className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  placeholder="ex. Legal Analyst"
                />
              </div>
              <div className="space-y-2">
                <label className="text-xs text-white/50 uppercase tracking-wider">
                  Cargo (role)
                </label>
                <input
                  required
                  className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                  value={form.role}
                  onChange={(e) => setForm({ ...form, role: e.target.value })}
                  placeholder="ex. Legal Analyst"
                />
              </div>
            </div>
            <div className="grid gap-4 md:grid-cols-3">
              <div className="space-y-2">
                <label className="text-xs text-white/50 uppercase tracking-wider">
                  Departamento
                </label>
                <input
                  required
                  className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                  value={form.department}
                  onChange={(e) => setForm({ ...form, department: e.target.value })}
                  placeholder="ex. Jurídico"
                />
              </div>
              <div className="space-y-2">
                <label className="text-xs text-white/50 uppercase tracking-wider">
                  Superior (opcional)
                </label>
                <select
                  className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                  value={form.reportsTo}
                  onChange={(e) => setForm({ ...form, reportsTo: e.target.value })}
                >
                  <option value="">Sem superior (nível 1)</option>
                  {agents
                    .filter((a) => a.level < 3)
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.id} — {a.role}
                      </option>
                    ))}
                </select>
              </div>
              <div className="space-y-2">
                <label className="text-xs text-white/50 uppercase tracking-wider">
                  Ferramentas permitidas (vírgula)
                </label>
                <input
                  className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                  value={form.allowedTools}
                  onChange={(e) =>
                    setForm({ ...form, allowedTools: e.target.value })
                  }
                  placeholder="ex. web_search, web_fetch"
                />
              </div>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-2">
                <label className="text-xs text-white/50 uppercase tracking-wider">
                  Objetivo
                </label>
                <input
                  className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                  value={form.objective}
                  onChange={(e) => setForm({ ...form, objective: e.target.value })}
                  placeholder="Objetivo principal do agente"
                />
              </div>
              <div className="space-y-2">
                <label className="text-xs text-white/50 uppercase tracking-wider">
                  Instruções iniciais (versionadas)
                </label>
                <input
                  className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                  value={form.instructions}
                  onChange={(e) =>
                    setForm({ ...form, instructions: e.target.value })
                  }
                  placeholder="Instruções permanentes do agente"
                />
              </div>
            </div>
            <Button
              type="submit"
              variant="emerald"
              disabled={creating || !form.name || !form.role || !form.department}
            >
              <Bot className="w-4 h-4 mr-2" />
              {creating ? "Criando..." : "Criar agente"}
            </Button>
          </form>
        </Card>
      )}

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left border-collapse">
          <thead>
            <tr className="border-b border-border">
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Nome / Cargo</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Departamento</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Superior</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Status</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Tarefas atuais</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Última atividade</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Erros</th>
              <th className="pb-3 text-right text-white/50 uppercase tracking-wider text-xs">Ações</th>
            </tr>
          </thead>
          <tbody>
            {agents.length === 0 ? (
              <tr>
                <td colSpan={8} className="text-center py-8 text-white/50">
                  Nenhum agente cadastrado. O seed da hierarquia roda no boot da API.
                </td>
              </tr>
            ) : (
              agents.map((agent) => {
                const currentTasks = tasks.filter(
                  (t) =>
                    t.agentId === agent.id &&
                    (t.status === "running" ||
                      t.status === "pending" ||
                      t.status === "blocked")
                );
                return (
                  <tr
                    key={agent.id}
                    className="border-b border-border/50 hover:bg-surface-elevated/50 transition-colors"
                  >
                    <td className="p-3">
                      <div className="font-medium text-white">{agent.name}</div>
                      <div className="text-xs text-white/50">
                        {agent.role} · {agent.id} · nível {agent.level}
                      </div>
                    </td>
                    <td className="p-3 text-white/80">{agent.department}</td>
                    <td className="p-3 text-white/70 font-mono text-xs">
                      {agent.reportsTo ?? "Proprietário"}
                    </td>
                    <td className="p-3">
                      <span
                        className={cn(
                          "text-[10px] uppercase tracking-wider font-semibold px-2 py-1 rounded",
                          STATUS_STYLE[agent.status] ?? "bg-white/10 text-white/50"
                        )}
                      >
                        {agent.status}
                      </span>
                    </td>
                    <td className="p-3 text-white/80 text-xs">
                      {currentTasks.length === 0
                        ? "—"
                        : `${currentTasks.length} (${currentTasks
                            .slice(0, 2)
                            .map((t) => t.title.slice(0, 24))
                            .join("; ")}${currentTasks.length > 2 ? "…" : ""})`}
                    </td>
                    <td className="p-3 text-white/50 text-xs">
                      {formatDate(agent.updatedAt)}
                    </td>
                    <td className="p-3 text-xs">
                      {agent.status === "ERROR" ? (
                        <span className="text-red-400">Erro — ver perfil</span>
                      ) : (
                        <span className="text-white/40">—</span>
                      )}
                    </td>
                    <td className="p-3 text-right">
                      <div className="inline-flex items-center gap-1">
                        <Link
                          href={`/agents/${encodeURIComponent(agent.id)}`}
                          title="Perfil do agente"
                          className="inline-flex h-8 w-8 items-center justify-center rounded-md bg-surface-elevated text-white/70 hover:text-emerald-light"
                        >
                          <Eye className="w-4 h-4" />
                        </Link>
                        {canManage && agent.status !== "WORKING" && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => void handleStatus(agent.id, "activate")}
                            title="Ativar"
                          >
                            <Play className="w-3 h-3" />
                          </Button>
                        )}
                        {isAdmin && agent.status !== "PAUSED" && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => void handleStatus(agent.id, "pause")}
                            title="Pausar"
                          >
                            <Pause className="w-3 h-3" />
                          </Button>
                        )}
                        {isAdmin && agent.status !== "DISABLED" && (
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => void handleStatus(agent.id, "disable")}
                            title="Desativar"
                          >
                            <Power className="w-3 h-3 text-red-400" />
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
