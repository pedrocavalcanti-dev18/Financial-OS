"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw, Building2 } from "lucide-react";
import { listAgents, type Agent } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

function OrgNode({
  agent,
  byParent,
  depth,
}: {
  agent: Agent;
  byParent: Map<string | null, Agent[]>;
  depth: number;
}) {
  const children = byParent.get(agent.id) ?? [];
  return (
    <div className={depth > 0 ? "ml-6 border-l border-border/60 pl-4" : ""}>
      <Link
        href={`/agents/${encodeURIComponent(agent.id)}`}
        className="block rounded-lg border border-border/50 bg-surface-elevated p-3 hover:border-emerald-dark/60 transition-colors"
      >
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-sm font-medium text-white">{agent.name}</div>
            <div className="text-xs text-white/50">
              {agent.role} · {agent.department} · nível {agent.level}
            </div>
          </div>
          <span className="text-[10px] uppercase tracking-wider rounded px-2 py-1 bg-emerald-dark/10 text-emerald-light">
            {agent.status}
          </span>
        </div>
      </Link>
      {children.length > 0 && (
        <div className="mt-2 space-y-2">
          {children.map((child) => (
            <OrgNode
              key={child.id}
              agent={child}
              byParent={byParent}
              depth={depth + 1}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export default function OrganizationPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setAgents(await listAgents());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar organograma");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const byParent = new Map<string | null, Agent[]>();
  for (const agent of agents) {
    const key = agent.reportsTo ?? null;
    byParent.set(key, [...(byParent.get(key) ?? []), agent]);
  }
  const roots = byParent.get(null) ?? [];
  const departments = Array.from(new Set(agents.map((a) => a.department))).sort();

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Organograma</h1>
          <p className="text-white/60 text-sm">
            Hierarquia, subordinação e departamentos. Dados reais do registro de agentes.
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

      <Card>
        <div className="flex items-center gap-2 mb-4">
          <Building2 className="w-5 h-5 text-emerald-light" />
          <h2 className="text-sm font-semibold text-white">Departamentos</h2>
        </div>
        <div className="flex flex-wrap gap-2">
          {departments.length === 0 ? (
            <span className="text-sm text-white/40">Nenhum departamento.</span>
          ) : (
            departments.map((d) => (
              <span
                key={d}
                className="rounded-lg border border-border/50 bg-black/40 px-3 py-1 text-xs text-white/80"
              >
                {d} ({agents.filter((a) => a.department === d).length})
              </span>
            ))
          )}
        </div>
      </Card>

      <Card>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-white/70 uppercase tracking-wider">
            Nível 0 — Proprietário
          </h2>
          <span className="text-xs text-white/40">autoridade máxima</span>
        </div>
        <div className="space-y-3">
          {roots.length === 0 ? (
            <p className="text-sm text-white/40">
              Nenhum agente raiz. Rode o seed da hierarquia no boot da API.
            </p>
          ) : (
            roots.map((root) => (
              <OrgNode key={root.id} agent={root} byParent={byParent} depth={0} />
            ))
          )}
        </div>
      </Card>
    </div>
  );
}
