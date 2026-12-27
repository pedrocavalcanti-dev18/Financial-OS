"use client";

import { useCallback, useEffect, useState } from "react";
import { Briefcase } from "lucide-react";
import { listTasks, type Task } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

export default function ProjectsPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setTasks(await listTasks());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Erro ao carregar projetos");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const projects = Array.from(
    new Set(tasks.map((t) => t.title.split(" ")[0]))
  ).map((name) => ({
    name,
    tasks: tasks.filter((t) => t.title.startsWith(name)),
  }));

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Projetos</h1>
        <p className="text-white/60 text-sm">
          Gerenciamento de projetos associados a tarefas e agentes. Dados da API em tempo real.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-500/30 bg-red-500/5 p-4">
          <p className="text-sm text-red-400">{error}</p>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        {projects.length === 0 ? (
          <Card>
            <div className="p-6 text-center">
              <Briefcase className="w-10 h-10 text-white/40 mx-auto mb-3" />
              <p className="text-white/50 text-sm">
                Nenhum projeto detectado. Crie tarefas na página de Tarefas para gerar projetos automaticamente.
              </p>
            </div>
          </Card>
        ) : (
          projects.map((project) => (
            <Card key={project.name}>
              <div className="p-6">
                <h3 className="text-sm font-semibold text-white capitalize mb-2">
                  {project.name}
                </h3>
                <div className="space-y-2">
                  {project.tasks.map((t) => (
                    <div key={t.id} className="flex items-center justify-between p-2 rounded bg-black/30 text-xs">
                      <span className="text-white/80 truncate max-w-[140px]">{t.title}</span>
                      <span
                        className={cn(
                          "text-[9px] uppercase tracking-wider font-semibold px-1.5 py-0.5 rounded",
                          t.status === "completed"
                            ? "bg-emerald-dark/10 text-emerald-light"
                            : t.status === "running"
                              ? "bg-blue-500/10 text-blue-400"
                              : "bg-text/10 text-text/50"
                        )}
                      >
                        {t.status}
                      </span>
                    </div>
                  ))}
                  {project.tasks.length === 0 && (
                    <p className="text-xs text-white/50">Sem tarefas neste projeto.</p>
                  )}
                </div>
                <div className="mt-3 pt-3 border-t border-border/50 flex items-center gap-1 text-xs text-white/50">
                  <Briefcase className="w-3 h-3" />
                  <span>{project.tasks.length} tarefa(s)</span>
                </div>
              </div>
            </Card>
          ))
        )}
      </div>

      <div className="rounded-lg border border-emerald-dark/30 bg-emerald-dark/5 p-4">
        <p className="text-xs text-emerald-light">
          Projetos são derivados automaticamente das tarefas cadastradas na API. Nenhum dado fictício é exibido.
        </p>
      </div>
    </div>
  );
}
