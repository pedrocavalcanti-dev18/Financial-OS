"use client";

import { useCallback, useEffect, useState } from "react";
import type { ElementType } from "react";
import { Activity, Clock, RefreshCw } from "lucide-react";
import { listTasks, listAgents, type Task, type Agent } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

const activityMap: Record<string, { icon: ElementType; color: string }> = {
  created: { icon: Activity, color: "text-emerald-light" },
  started: { icon: Clock, color: "text-blue-400" },
  stopped: { icon: Clock, color: "text-white/50" },
  error: { icon: Activity, color: "text-red-400" },
  deleted: { icon: Activity, color: "text-white/40" },
};

export default function ActivityPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [t, a] = await Promise.all([listTasks(), listAgents()]);
      setTasks(t);
      setAgents(a);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar atividade");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const events = [
    ...agents.map((a) => ({
      id: `agent-${a.id}`,
      type: "created",
      agentName: a.name,
      timestamp: a.createdAt,
      details: `Agente "${a.name}" cadastrado no departamento ${a.department}`,
    })),
    ...tasks.map((t) => ({
      id: `task-${t.id}`,
      type: t.status,
      agentName: t.agentId
        ? (agents.find((a) => a.id === t.agentId)?.name ?? "desconhecido")
        : "não atribuído",
      timestamp: t.createdAt,
      details: `Tarefa "${t.title}" (${t.status})`,
    })),
  ].sort(
    (a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime()
  );

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Atividade</h1>
          <p className="text-white/60 text-sm">
            Log de atividades e eventos derivados dos agentes e tarefas.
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

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left border-collapse">
          <thead>
            <tr className="border-b border-border">
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Hora</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Tipo</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Agente</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Detalhes</th>
            </tr>
          </thead>
          <tbody>
            {events.length === 0 ? (
              <tr>
                <td colSpan={4} className="text-center py-8 text-white/50">
                  Nenhuma atividade registrada. Cadastre agentes e crie tarefas
                  para gerar eventos.
                </td>
              </tr>
            ) : (
              events.slice(0, 20).map((event) => {
                const color = activityMap[event.type]?.color ?? "text-white/50";
                return (
                  <tr
                    key={event.id}
                    className="border-b border-border/50 hover:bg-surface-elevated/50 transition-colors"
                  >
                    <td className="p-3 text-white/40 font-mono text-xs">
                      {new Date(event.timestamp).toLocaleString("pt-BR", {
                        hour: "2-digit",
                        minute: "2-digit",
                      })}
                    </td>
                    <td className="p-3">
                      <span
                        className={cn(
                          "text-[10px] uppercase tracking-wider font-semibold",
                          color
                        )}
                      >
                        {event.type}
                      </span>
                    </td>
                    <td className="p-3 text-white/80 font-mono text-xs">
                      {event.agentName}
                    </td>
                    <td className="p-3 text-white/90">{event.details}</td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <div className="rounded-lg border border-emerald-dark/30 bg-emerald-dark/5 p-4">
        <p className="text-xs text-emerald-light">
          Os eventos são derivados dos dados reais de agentes e tarefas da API.
          Nenhum dado fictício é exibido.
        </p>
      </div>
    </div>
  );
}
