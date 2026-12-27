/**
 * @ai-company-os/model-router/service
 * Roteamento de modelos LLM com prioridade, preferência e fallback por
 * departamento. Persistência delegada a ModelRouteRepository.
 */

import { randomUUID } from "node:crypto";
import type { Agent } from "@ai-company-os/agent-core";
import type {
  ModelRoute,
  ModelRouteRepository,
  ModelSelection,
  RegisterRouteInput,
  ResolveRouteInput,
} from "./types.js";
import { MODEL_PROVIDERS } from "./types.js";

export interface ModelRouterServiceOptions {
  now?: () => Date;
  newId?: () => string;
}

export class ModelRouterService {
  constructor(
    private readonly repo: ModelRouteRepository,
    private readonly options: ModelRouterServiceOptions = {}
  ) {}

  private nowIso(): string {
    return (this.options.now?.() ?? new Date()).toISOString();
  }

  private nextId(): string {
    return (
      this.options.newId?.() ??
      `route_${randomUUID().replace(/-/g, "").slice(0, 12)}`
    );
  }

  async registerRoute(input: RegisterRouteInput): Promise<ModelRoute> {
    if (!MODEL_PROVIDERS.includes(input.provider)) {
      throw new Error(
        `provider deve ser um de: ${MODEL_PROVIDERS.join(", ")}`
      );
    }
    if (!input.model?.trim()) throw new Error("model é obrigatório");
    if (!input.agentId?.trim()) throw new Error("agentId é obrigatório");

    const route: ModelRoute = {
      id: this.nextId(),
      provider: input.provider,
      model: input.model.trim(),
      agentId: input.agentId.trim(),
      department: input.department?.trim() || undefined,
      priority: input.priority ?? 10,
      createdAt: this.nowIso(),
    };
    return this.repo.create(route);
  }

  async listModelRoutes(): Promise<ModelRoute[]> {
    return this.repo.list();
  }

  async removeRoute(routeId: string): Promise<boolean> {
    return this.repo.remove(routeId);
  }

  async resolveRoute(input: ResolveRouteInput): Promise<ModelSelection | null> {
    const all = await this.repo.list();

    // 1. Rotas específicas do agente
    let candidates = all.filter((r) => r.agentId === input.agentId);

    // 2. Fallback: rotas registradas para o departamento
    if (candidates.length === 0 && input.department) {
      candidates = all.filter((r) => r.department === input.department);
    }
    if (candidates.length === 0) return null;

    if (input.preferredProvider || input.preferredModel) {
      const preferred = candidates.find(
        (r) =>
          (!input.preferredProvider ||
            r.provider === input.preferredProvider) &&
          (!input.preferredModel || r.model === input.preferredModel)
      );
      if (preferred) {
        return {
          route: preferred,
          config: { provider: preferred.provider, model: preferred.model },
          reason: "Rota preferida correspondente",
        };
      }
    }

    const sorted = [...candidates].sort(
      (a, b) =>
        a.priority - b.priority || a.createdAt.localeCompare(b.createdAt)
    );
    const best = sorted[0];
    return {
      route: best,
      config: { provider: best.provider, model: best.model },
      reason:
        best.agentId === input.agentId
          ? "Rota de maior prioridade para o agente"
          : "Fallback por departamento",
    };
  }

  async resolveRouteForAgent(
    agent: Agent,
    overrides?: Partial<ResolveRouteInput>
  ): Promise<ModelSelection | null> {
    return this.resolveRoute({
      agentId: agent.id,
      department: agent.department,
      ...overrides,
    });
  }
}
