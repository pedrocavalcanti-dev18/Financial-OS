"use client";

import { useCallback, useEffect, useState } from "react";
import { Layers, RefreshCw } from "lucide-react";
import {
  listModelRoutes,
  registerModelRoute,
  type ModelRoute,
  type RegisterModelRouteInput,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export default function ModelsPage() {
  const [routes, setRoutes] = useState<ModelRoute[]>([]);
  const [loading, setLoading] = useState(false);
  const [registering, setRegistering] = useState(false);
  const [provider, setProvider] = useState("opencode");
  const [model, setModel] = useState("");
  const [agentId, setAgentId] = useState("");
  const [department, setDepartment] = useState("");
  const [priority, setPriority] = useState("1");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setRoutes(await listModelRoutes());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao listar rotas de modelo");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!model || !agentId) return;
    setRegistering(true);
    setError(null);
    try {
      const input: RegisterModelRouteInput = {
        provider,
        model,
        agentId,
        department: department || undefined,
        priority: priority ? parseInt(priority, 10) : undefined,
      };
      const newRoute = await registerModelRoute(input);
      setRoutes((prev) => [newRoute, ...prev]);
      setModel("");
      setAgentId("");
      setDepartment("");
      setPriority("1");
      setSuccess(`Rota de modelo registrada para ${newRoute.model}`);
      setTimeout(() => setSuccess(null), 4000);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Erro ao registrar rota de modelo"
      );
    } finally {
      setRegistering(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">
            Roteamento de Modelos
          </h1>
          <p className="text-white/60 text-sm">
            Qual modelo LLM cada agente deve usar. Dados da API em tempo real.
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
        <div className="flex items-center gap-2 mb-4">
          <Layers className="w-5 h-5 text-emerald-light" />
          <h3 className="text-sm font-semibold text-white">
            Registrar rota de modelo
          </h3>
        </div>
        <form onSubmit={handleRegister} className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <div className="space-y-2">
              <label className="text-xs text-white/50 uppercase tracking-wider">
                Provedor
              </label>
              <select
                className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
              >
                <option value="opencode">OpenCode</option>
                <option value="openai">OpenAI</option>
                <option value="anthropic">Anthropic</option>
              </select>
            </div>
            <div className="space-y-2">
              <label className="text-xs text-white/50 uppercase tracking-wider">
                Modelo
              </label>
              <input
                className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder="ex. gpt-4o-mini"
              />
            </div>
            <div className="space-y-2">
              <label className="text-xs text-white/50 uppercase tracking-wider">
                ID do agente
              </label>
              <input
                className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                value={agentId}
                onChange={(e) => setAgentId(e.target.value)}
                placeholder="ex. agent_1"
              />
            </div>
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-2">
              <label className="text-xs text-white/50 uppercase tracking-wider">
                Departamento (opcional)
              </label>
              <input
                className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                value={department}
                onChange={(e) => setDepartment(e.target.value)}
                placeholder="ex. Operacional"
              />
            </div>
            <div className="space-y-2">
              <label className="text-xs text-white/50 uppercase tracking-wider">
                Prioridade (menor = maior)
              </label>
              <input
                className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                value={priority}
                onChange={(e) => setPriority(e.target.value)}
                placeholder="10"
              />
            </div>
          </div>
          <Button
            type="submit"
            variant="emerald"
            disabled={registering || !model || !agentId}
          >
            {registering ? "Registrando..." : "Registrar rota"}
          </Button>
        </form>
      </Card>

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left border-collapse">
          <thead>
            <tr className="border-b border-border">
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">ID</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Provedor</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Modelo</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Agente</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Departamento</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Prioridade</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Criado em</th>
            </tr>
          </thead>
          <tbody>
            {routes.length === 0 ? (
              <tr>
                <td colSpan={7} className="text-center py-8 text-white/50">
                  Nenhuma rota de modelo registrada. Use o formulário acima para
                  criar a primeira.
                </td>
              </tr>
            ) : (
              routes.map((route) => (
                <tr
                  key={route.id}
                  className="border-b border-border/50 hover:bg-surface-elevated/50 transition-colors"
                >
                  <td className="p-3 text-white/40 font-mono text-xs">{route.id}</td>
                  <td className="p-3 text-white/80 capitalize">{route.provider}</td>
                  <td className="p-3 text-white font-medium">{route.model}</td>
                  <td className="p-3 text-white/80 font-mono text-xs">{route.agentId}</td>
                  <td className="p-3 text-white/80">{route.department ?? "—"}</td>
                  <td className="p-3 text-white/80 font-mono text-xs">{route.priority}</td>
                  <td className="p-3 text-white/40 text-xs">
                    {new Date(route.createdAt).toLocaleDateString("pt-BR")}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
