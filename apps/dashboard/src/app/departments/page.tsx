"use client";

import { useCallback, useEffect, useState } from "react";
import { Building2, Users, RefreshCw } from "lucide-react";
import { listAgents, type Agent } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

export default function DepartmentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setAgents(await listAgents());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar departamentos");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const departments = Array.from(new Set(agents.map((a) => a.department))).sort();
  const agentsByDept = departments.map((dept) => {
    const deptAgents = agents.filter((a) => a.department === dept);
    return {
      department: dept,
      agents: deptAgents,
      active: deptAgents.filter((a) => a.status === "WORKING").length,
    };
  });

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Departamentos</h1>
          <p className="text-white/60 text-sm">
            Departamentos derivados dos agentes cadastrados. Os sete
            departamentos operacionais serão implementados na Ordem 003.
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
        {departments.length === 0 ? (
          <Card>
            <div className="text-center py-4">
              <Building2 className="w-10 h-10 text-white/40 mx-auto mb-3" />
              <p className="text-white/50 text-sm">
                Nenhum departamento cadastrado. Cadastre agentes na página de
                Agentes.
              </p>
            </div>
          </Card>
        ) : (
          agentsByDept.map((dept) => (
            <Card key={dept.department}>
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Building2 className="w-5 h-5 text-emerald-light" />
                  <h3 className="text-sm font-semibold text-white capitalize">
                    {dept.department}
                  </h3>
                </div>
                <span
                  className={cn(
                    "text-[10px] uppercase tracking-wider font-semibold px-2 py-1 rounded",
                    dept.active > 0
                      ? "bg-emerald-dark/10 text-emerald-light"
                      : "bg-white/10 text-white/50"
                  )}
                >
                  {dept.active} ativo(s)
                </span>
              </div>
              <div className="space-y-2">
                {dept.agents.map((a) => (
                  <div
                    key={a.id}
                    className="flex items-center justify-between p-2 rounded bg-black/40 text-xs"
                  >
                    <span className="text-white/80">{a.name}</span>
                    <span
                      className={cn(
                        "text-[9px] uppercase tracking-wider font-semibold px-1.5 py-0.5 rounded",
                        a.status === "WORKING"
                          ? "bg-emerald-dark/10 text-emerald-light"
                          : "bg-white/10 text-white/50"
                      )}
                    >
                      {a.status}
                    </span>
                  </div>
                ))}
              </div>
              <div className="mt-3 pt-3 border-t border-border/50 flex items-center gap-1 text-xs text-white/50">
                <Users className="w-3 h-3" />
                <span>{dept.agents.length} agente(s)</span>
              </div>
            </Card>
          ))
        )}
      </div>

      <div className="rounded-lg border border-emerald-dark/30 bg-emerald-dark/5 p-4">
        <p className="text-xs text-emerald-light">
          Os sete departamentos operacionais serão implementados na Ordem 003,
          após o núcleo multiagentes estar em funcionamento.
        </p>
      </div>
    </div>
  );
}
