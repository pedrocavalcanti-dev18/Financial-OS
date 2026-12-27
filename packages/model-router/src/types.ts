/**
 * @ai-company-os/model-router/types
 * Tipos e portas do roteamento de modelos LLM.
 */

import type { Agent } from "@ai-company-os/agent-core";

export type ModelProvider = "opencode" | "openai" | "anthropic";

export const MODEL_PROVIDERS: readonly ModelProvider[] = [
  "opencode",
  "openai",
  "anthropic",
] as const;

export interface ModelConfig {
  provider: ModelProvider;
  model: string;
  temperature?: number;
  maxTokens?: number;
}

export interface ModelRoute {
  id: string;
  provider: ModelProvider;
  model: string;
  agentId: string;
  department?: string;
  priority: number; // menor = maior prioridade
  createdAt: string;
}

export interface RegisterRouteInput {
  provider: ModelProvider;
  model: string;
  agentId: string;
  department?: string;
  priority?: number;
}

export interface ModelSelection {
  route: ModelRoute;
  config: ModelConfig;
  reason: string;
}

export interface ResolveRouteInput {
  agentId: string;
  department?: string;
  preferredProvider?: ModelProvider;
  preferredModel?: string;
}

/** Porta de persistência das rotas de modelo. */
export interface ModelRouteRepository {
  list(): Promise<ModelRoute[]>;
  create(route: ModelRoute): Promise<ModelRoute>;
  remove(id: string): Promise<boolean>;
}

export type { Agent };
