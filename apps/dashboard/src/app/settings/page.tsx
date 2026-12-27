"use client";

import { useEffect, useState } from "react";
import { Settings, Bell, Lock, Globe, Palette } from "lucide-react";
import { getHealth, type HealthStatus } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/cn";

const settingsGroups = [
  {
    title: "Geral",
    icon: Settings,
    description: "Configurações básicas do sistema.",
  },
  {
    title: "Notificações",
    icon: Bell,
    description: "Preferências de alertas e notificações.",
  },
  {
    title: "Segurança",
    icon: Lock,
    description: "Senhas, chaves de API e controle de acesso.",
  },
  {
    title: "Integração OpenCode",
    icon: Globe,
    description: "Configuração do SDK da OpenCode para agentes.",
  },
  {
    title: "Tema",
    icon: Palette,
    description: "Aparência dark mode e cores da marca.",
  },
];

export default function SettingsPage() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch(() => setHealth(null))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Configurações</h1>
        <p className="text-white/60 text-sm">
          Preferências do sistema e integrações. Dados da API em tempo real.
        </p>
      </div>

      <Card>
        <h3 className="text-sm font-semibold text-white/70 uppercase tracking-wider mb-4">
          Status dos serviços
        </h3>
        {loading ? (
          <div className="text-white/50 text-sm">Carregando...</div>
        ) : health ? (
          <div className="space-y-3">
            {health.persistence && (
              <div className="flex items-center justify-between">
                <span className="text-sm text-white/80">Persistência</span>
                <span className="text-[10px] uppercase tracking-wider font-semibold px-2 py-1 rounded bg-emerald-dark/10 text-emerald-light">
                  {health.persistence}
                </span>
              </div>
            )}
            {health.adapter && (
              <div className="flex items-center justify-between">
                <span className="text-sm text-white/80">Motor de execução</span>
                <span className="text-[10px] uppercase tracking-wider font-semibold px-2 py-1 rounded bg-emerald-dark/10 text-emerald-light">
                  {health.adapter}
                </span>
              </div>
            )}
            {(
              [
                { label: "API", key: "api" },
                { label: "Banco de dados", key: "database" },
                { label: "Redis", key: "redis" },
              ] as const
            ).map((svc) => {
              const status = health.services[svc.key];
              return (
                <div key={svc.key} className="flex items-center justify-between">
                  <span className="text-sm text-white/80">{svc.label}</span>
                  <span
                    className={cn(
                      "text-[10px] uppercase tracking-wider font-semibold px-2 py-1 rounded",
                      status === "ok"
                        ? "bg-emerald-dark/10 text-emerald-light"
                        : "bg-white/10 text-white/50"
                    )}
                  >
                    {status === "ok" ? "Online" : "Offline"}
                  </span>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="text-white/50 text-sm">
            Não foi possível obter o status.
          </div>
        )}
      </Card>

      <div className="space-y-3">
        {settingsGroups.map((group) => {
          const Icon = group.icon;
          return (
            <Card key={group.title}>
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-lg bg-black/50 border border-border/50 flex items-center justify-center">
                  <Icon className="w-4 h-4 text-white/50" />
                </div>
                <div>
                  <h3 className="text-sm font-medium text-white">{group.title}</h3>
                  <p className="text-xs text-white/50">{group.description}</p>
                </div>
              </div>
            </Card>
          );
        })}
      </div>

      <div className="rounded-lg border border-emerald-dark/30 bg-emerald-dark/5 p-4">
        <p className="text-xs text-emerald-light">
          As credenciais e chaves de API devem ser definidas no arquivo `.env`
          na raiz do repositório (não versionado).
        </p>
      </div>
    </div>
  );
}
