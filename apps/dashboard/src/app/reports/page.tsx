"use client";

import { useCallback, useEffect, useState } from "react";
import { BarChart3, RefreshCw } from "lucide-react";
import { listTasks, listAgents, type Task, type Agent } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

export default function ReportsPage() {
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
      setError(err instanceof Error ? err.message : "Erro ao carregar relatórios");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const completed = tasks.filter((t) => t.status === "completed").length;
  const pending = tasks.filter((t) => t.status === "pending").length;
  const failed = tasks.filter((t) => t.status === "failed").length;
  const running = tasks.filter((t) => t.status === "running").length;
  const totalAgents = agents.length;
  const activeAgents = agents.filter((a) => a.status === "WORKING").length;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Relatórios</h1>
          <p className="text-white/60 text-sm">
            Relatórios de desempenho e uso do sistema. Dados da API em tempo
            real.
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

      <div className="grid gap-4 md:grid-cols-3">
        <Card>
          <BarChart3 className="w-6 h-6 text-emerald-light mb-3" />
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Tarefas registradas
          </span>
          <div className="mt-1 text-3xl font-bold text-white">{tasks.length}</div>
        </Card>
        <Card>
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Tarefas concluídas
          </span>
          <div className="mt-1 text-3xl font-bold text-white">{completed}</div>
        </Card>
        <Card>
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Agentes ativos
          </span>
          <div className="mt-1 text-3xl font-bold text-white">{activeAgents}</div>
        </Card>
      </div>

      <div className="grid gap-4 md:grid-cols-4">
        <Card>
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Pendentes
          </span>
          <div className="mt-1 text-3xl font-bold text-white">{pending}</div>
        </Card>
        <Card>
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Em execução
          </span>
          <div className="mt-1 text-3xl font-bold text-blue-400">{running}</div>
        </Card>
        <Card>
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Falhas
          </span>
          <div className="mt-1 text-3xl font-bold text-red-400">{failed}</div>
        </Card>
        <Card>
          <span className="text-xs text-white/50 uppercase tracking-wider">
            Total de agentes
          </span>
          <div className="mt-1 text-3xl font-bold text-white">{totalAgents}</div>
        </Card>
      </div>

      <div className="rounded-lg border border-emerald-dark/30 bg-emerald-dark/5 p-4">
        <p className="text-xs text-emerald-light">
          Todos os valores são derivados dos dados reais da API. Nenhum dado
          fictício é exibido.
        </p>
      </div>
    </div>
  );
}
