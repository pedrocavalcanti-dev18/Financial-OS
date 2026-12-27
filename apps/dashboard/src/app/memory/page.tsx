"use client";

import { useCallback, useEffect, useState } from "react";
import { Database, Search, RefreshCw } from "lucide-react";
import {
  listMemories,
  searchMemory,
  storeMemory,
  type MemoryEntry,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export default function MemoryPage() {
  const [memories, setMemories] = useState<MemoryEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [searching, setSearching] = useState(false);
  const [agentId, setAgentId] = useState("");
  const [query, setQuery] = useState("");
  const [content, setContent] = useState("");
  const [embeddingStr, setEmbeddingStr] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!agentId) return;
    setLoading(true);
    setError(null);
    try {
      setMemories(await listMemories(agentId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao listar memórias");
    } finally {
      setLoading(false);
    }
  }, [agentId]);

  useEffect(() => {
    if (agentId) void refresh();
  }, [agentId, refresh]);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!agentId || !query) return;
    setSearching(true);
    setError(null);
    try {
      const results = await searchMemory({ agentId, query, limit: 5 });
      setMemories(results);
      setSuccess(`${results.length} memória(s) encontrada(s)`);
      setTimeout(() => setSuccess(null), 4000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao buscar memórias");
    } finally {
      setSearching(false);
    }
  };

  const handleStore = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!agentId || !content || !embeddingStr) return;
    setError(null);
    try {
      const embedding = embeddingStr.split(",").map((x) => parseFloat(x.trim()));
      if (embedding.some((n) => Number.isNaN(n))) {
        throw new Error(
          "Embedding deve conter apenas números separados por vírgula"
        );
      }
      await storeMemory({ agentId, content, embedding });
      setContent("");
      setEmbeddingStr("");
      setSuccess("Memória armazenada com sucesso");
      setTimeout(() => setSuccess(null), 4000);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao armazenar memória");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Memória</h1>
          <p className="text-white/60 text-sm">
            Memória vetorial dos agentes (PostgreSQL + pgvector). Dados da API
            em tempo real.
          </p>
        </div>
        <Button onClick={() => void refresh()} disabled={loading || !agentId}>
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
          <Search className="w-5 h-5 text-emerald-light" />
          <h3 className="text-sm font-semibold text-white">Busca semântica</h3>
        </div>
        <form onSubmit={handleSearch} className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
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
            <div className="space-y-2">
              <label className="text-xs text-white/50 uppercase tracking-wider">
                Consulta
              </label>
              <input
                className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="ex. relatório financeiro"
              />
            </div>
          </div>
          <Button
            type="submit"
            variant="emerald"
            disabled={searching || !agentId || !query}
          >
            {searching ? "Buscando..." : "Buscar memórias"}
          </Button>
        </form>
      </Card>

      <Card>
        <div className="flex items-center gap-2 mb-4">
          <Database className="w-5 h-5 text-emerald-light" />
          <h3 className="text-sm font-semibold text-white">Armazenar memória</h3>
        </div>
        <p className="text-xs text-white/50 mb-4">
          Insira um embedding com 1536 números separados por vírgula (ex:
          0.12,-0.05,0.87,...) para habilitar busca semântica via pgvector.
        </p>
        <form onSubmit={handleStore} className="space-y-4">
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
          <div className="space-y-2">
            <label className="text-xs text-white/50 uppercase tracking-wider">
              Conteúdo
            </label>
            <textarea
              className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white focus:outline-none focus:border-emerald-dark"
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="ex. Resumo da reunião de ontem"
              rows={2}
            />
          </div>
          <div className="space-y-2">
            <label className="text-xs text-white/50 uppercase tracking-wider">
              Embedding (1536 dimensões)
            </label>
            <input
              className="flex w-full rounded-lg border border-border bg-black px-3 py-2 text-white font-mono text-xs focus:outline-none focus:border-emerald-dark"
              value={embeddingStr}
              onChange={(e) => setEmbeddingStr(e.target.value)}
              placeholder="0.12,-0.05,0.87,..."
            />
          </div>
          <Button
            type="submit"
            variant="emerald"
            disabled={!agentId || !content || !embeddingStr}
          >
            Armazenar memória
          </Button>
        </form>
      </Card>

      <div className="overflow-x-auto">
        <table className="w-full text-sm text-left border-collapse">
          <thead>
            <tr className="border-b border-border">
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">ID</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Agente</th>
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Conteúdo</th>
              {agentId ? (
                <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">
                  Similaridade
                </th>
              ) : null}
              <th className="pb-3 text-white/50 uppercase tracking-wider text-xs">Criado em</th>
            </tr>
          </thead>
          <tbody>
            {memories.length === 0 ? (
              <tr>
                <td colSpan={agentId ? 5 : 4} className="text-center py-8 text-white/50">
                  {!agentId
                    ? "Informe o ID do agente para listar ou buscar memórias."
                    : loading
                      ? "Carregando memórias..."
                      : "Nenhuma memória encontrada para este agente."}
                </td>
              </tr>
            ) : (
              memories.map((mem) => (
                <tr
                  key={mem.id}
                  className="border-b border-border/50 hover:bg-surface-elevated/50 transition-colors"
                >
                  <td className="p-3 text-white/40 font-mono text-xs">{mem.id}</td>
                  <td className="p-3 text-white font-medium">{mem.agentId}</td>
                  <td className="p-3 text-white/80">{mem.content}</td>
                  {agentId ? (
                    <td className="p-3 text-white/40 text-xs">
                      {mem.similarity !== undefined
                        ? mem.similarity.toFixed(3)
                        : "—"}
                    </td>
                  ) : null}
                  <td className="p-3 text-white/40 text-xs">
                    {new Date(mem.createdAt).toLocaleDateString("pt-BR")}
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
