"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckSquare, Play, RefreshCw, AlertCircle } from "lucide-react";
import {
  listTasks,
  createTask,
  executeTask,
  type Task,
  type CreateTaskInput,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

export default function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(false);
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState("");
  const [agentId, setAgentId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setTasks(await listTasks());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao listar tarefas");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title) return;
    setCreating(true);
    setError(null);
    try {
      const input: CreateTaskInput = { title, agentId };
      const newTask = await createTask(input);
      setTasks((prev) => [newTask, ...prev]);
      setTitle("");
      setAgentId(null);
      setSuccess(`Tarefa "${newTask.title}" criada`);
      setTimeout(() => setSuccess(null), 4000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao criar tarefa");
    } finally {
      setCreating(false);
    }
  };

  const handleExecute = async (id: string) => {
    setError(null);
    try {
      const result = await executeTask(id);
      setSuccess(`Tarefa executada: ${result.status}`);
      setTimeout(() => setSuccess(null), 4000);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao executar tarefa");
    }
  };

  const statusColor = (status: Task["status"]) => {
    switch (status) {
      case "completed":
        return "bg-emerald-dark/10 text-emerald-light border border-emerald-dark/20";
      case "running":
        return "bg-blue-500/10 text-blue-400 border border-blue-500/20";
      case "failed":
        return "bg-red-500/10 text-red-400 border border-red-500/20";
      default:
        return "bg-white/10 text-white/50 border border-white/20";
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Tarefas</h1>
          <p className="text-white/60 text-sm">
            Execução e acompanhamento de tarefas dos agentes. Dados da API em
            tempo real.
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

      <Card>
        <h3 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-4">
          Nova tarefa
        </h3>
        <form onSubmit={handleCreate} className="space-y-4">
          <div className="space-y-2">
            <label className="text-xs text-white/50 uppercase tracking-wider">
              Título
            </label>
            <input
              className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="ex. Processar relatório mensal"
            />
          </div>
          <div className="space-y-2">
            <label className="text-xs text-white/50 uppercase tracking-wider">
              Agente responsável (opcional)
            </label>
            <input
              className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
              value={agentId ?? ""}
              onChange={(e) => setAgentId(e.target.value || null)}
              placeholder="ex. agent_1"
            />
            <p className="text-[10px] text-white/50 mt-1">
              Deixe vazio para criar sem agente atribuído.
            </p>
          </div>
          <Button type="submit" variant="emerald" disabled={creating || !title}>
            {creating ? "Criando..." : "Criar tarefa"}
          </Button>
        </form>
      </Card>

      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <CheckSquare className="w-6 h-6 text-emerald-light mb-3" />
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Concluídas
          </span>
          <div className="mt-1 text-3xl font-bold text-white">
            {tasks.filter((t) => t.status === "completed").length}
          </div>
        </Card>
        <Card>
          <Play className="w-6 h-6 text-blue-400 mb-3" />
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Pendentes
          </span>
          <div className="mt-1 text-3xl font-bold text-white">
            {tasks.filter((t) => t.status === "pending").length}
          </div>
        </Card>
        <Card>
          <AlertCircle className="w-6 h-6 text-red-400 mb-3" />
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Falhas
          </span>
          <div className="mt-1 text-3xl font-bold text-white">
            {tasks.filter((t) => t.status === "failed").length}
          </div>
        </Card>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left border-collapse">
          <thead>
            <tr className="border-b border-border">
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">ID</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Título</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Agente</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Status</th>
              <th className="pb-3 text-right text-white/50 uppercase tracking-wider text-xs">Ação</th>
            </tr>
          </thead>
          <tbody>
            {tasks.length === 0 ? (
              <tr>
                <td colSpan={5} className="text-center py-8 text-white/50">
                  Nenhuma tarefa registrada. Use o formulário acima para criar a
                  primeira.
                </td>
              </tr>
            ) : (
              tasks.map((task) => (
                <tr
                  key={task.id}
                  className="border-b border-border/50 hover:bg-surface-elevated/50 transition-colors"
                >
                  <td className="p-3 text-white/40 font-mono text-xs">{task.id}</td>
                  <td className="p-3 text-white font-medium">
                    {task.title}
                    {task.result && (
                      <div
                        className="mt-1 max-w-md truncate text-xs text-white/50"
                        title={task.result}
                      >
                        ↳ {task.result}
                      </div>
                    )}
                  </td>
                  <td className="p-3 text-white/70 font-mono text-xs">
                    {task.agentId ?? "—"}
                  </td>
                  <td className="p-3">
                    <span
                      className={cn(
                        "text-[10px] uppercase tracking-wider font-semibold px-2 py-1 rounded",
                        statusColor(task.status)
                      )}
                    >
                      {task.status}
                    </span>
                    {task.error && (
                      <div className="mt-1 text-[10px] text-red-400">{task.error}</div>
                    )}
                  </td>
                  <td className="p-3 text-right">
                    {task.status === "pending" && task.agentId ? (
                      <Button
                        size="sm"
                        variant="emerald"
                        onClick={() => void handleExecute(task.id)}
                        disabled={loading}
                      >
                        <Play className="w-3 h-3 mr-1" />
                        Executar
                      </Button>
                    ) : (
                      <span className="text-[10px] text-white/50">
                        {task.status === "completed"
                          ? "Concluída"
                          : task.status === "failed"
                            ? "Falhou"
                            : task.status === "running"
                              ? "Em execução"
                              : "Sem agente"}
                      </span>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {tasks.length > 0 && (
        <div className="mt-3 flex items-center gap-2 text-xs text-white/50">
          <span className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-emerald-light" />
            Concluída
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-blue-400" />
            Executando
          </span>
          <span className="ml-auto text-white/50">
            Total: {tasks.length} tarefa(s)
          </span>
        </div>
      )}
    </div>
  );
}
