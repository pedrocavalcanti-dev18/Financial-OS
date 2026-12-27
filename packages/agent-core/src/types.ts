/**
 * @ai-company-os/agent-core/types
 * Tipos e portas do registro de agentes, hierarquia e execução.
 */

import type { Result } from "@ai-company-os/shared";

export type AgentStatus =
  | "CREATED"
  | "IDLE"
  | "WORKING"
  | "WAITING"
  | "REVIEW"
  | "PAUSED"
  | "ERROR"
  | "DISABLED";

export const AGENT_STATUSES: readonly AgentStatus[] = [
  "CREATED",
  "IDLE",
  "WORKING",
  "WAITING",
  "REVIEW",
  "PAUSED",
  "ERROR",
  "DISABLED",
] as const;

export type AgentLevel = 0 | 1 | 2 | 3;

export type MemoryScope = "individual" | "department" | "project" | "shared";

export const MEMORY_SCOPES: readonly MemoryScope[] = [
  "individual",
  "department",
  "project",
  "shared",
] as const;

export interface AgentModelConfig {
  provider?: string;
  model: string;
  effort?: "off" | "low" | "medium" | "high" | "max";
}

export interface AgentLimits {
  maxTurns?: number;
  timeoutMs?: number;
  maxAttempts?: number;
  maxDepth?: number;
  maxConcurrentTasks?: number;
}

export interface Agent {
  id: string;
  name: string;
  /** Cargo curto/exibido (ex.: "Chief of Staff"). */
  role: string;
  /** Título formal do cargo (ex.: "Diretor de Coordenação Geral"). */
  title: string;
  department: string;
  description: string;
  objective: string;
  responsibilities: string[];
  instructions: string;
  instructionsVersion: number;
  level: AgentLevel;
  reportsTo: string | null;
  allowedTools: string[];
  memoryScopes: MemoryScope[];
  model: AgentModelConfig;
  limits: AgentLimits;
  status: AgentStatus;
  sessionId: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface CreateAgentInput {
  id?: string;
  name: string;
  role: string;
  title?: string;
  department: string;
  description?: string;
  objective?: string;
  responsibilities?: string[];
  instructions?: string;
  reportsTo?: string | null;
  allowedTools?: string[];
  memoryScopes?: MemoryScope[];
  model?: Partial<AgentModelConfig>;
  limits?: AgentLimits;
  level?: AgentLevel;
  status?: AgentStatus;
  createdBy?: string;
}

export interface UpdateAgentInput {
  name?: string;
  role?: string;
  title?: string;
  department?: string;
  description?: string;
  objective?: string;
  responsibilities?: string[];
  reportsTo?: string | null;
  allowedTools?: string[];
  memoryScopes?: MemoryScope[];
  model?: Partial<AgentModelConfig>;
  limits?: AgentLimits;
  level?: AgentLevel;
}

export interface AgentRepositoryPatch extends UpdateAgentInput {
  status?: AgentStatus;
  sessionId?: string | null;
  instructions?: string;
  instructionsVersion?: number;
  updatedAt: string;
}

export interface AgentHistoryEntry {
  id: string;
  agentId: string;
  action: string;
  actor: string;
  details?: unknown;
  createdAt: string;
}

export interface AgentInstructionVersion {
  id: string;
  agentId: string;
  version: number;
  instructions: string;
  createdBy: string;
  createdAt: string;
}

export interface AgentRepository {
  list(): Promise<Agent[]>;
  get(id: string): Promise<Agent | undefined>;
  create(agent: Agent): Promise<Agent>;
  update(id: string, patch: AgentRepositoryPatch): Promise<Agent | undefined>;
  delete(id: string): Promise<Agent | undefined>;
  addHistory(
    entry: Omit<AgentHistoryEntry, "id" | "createdAt"> & { createdAt?: string }
  ): Promise<AgentHistoryEntry>;
  listHistory(agentId: string): Promise<AgentHistoryEntry[]>;
  addInstructionVersion(
    entry: Omit<AgentInstructionVersion, "id" | "createdAt"> & {
      createdAt?: string;
    }
  ): Promise<AgentInstructionVersion>;
  listInstructionVersions(agentId: string): Promise<AgentInstructionVersion[]>;
}

export interface AgentEvent {
  type:
    | "created"
    | "updated"
    | "instructions_updated"
    | "status_changed"
    | "started"
    | "stopped"
    | "deleted"
    | "prompted"
    | "error";
  agentId: string;
  timestamp: string;
  details?: unknown;
}

export interface AgentExecutionTask {
  id: string;
  title: string;
  description?: string;
  objective?: string;
  expectedFormat?: string;
}

export interface AgentExecutionRequest {
  executionId?: string;
  agent: Agent;
  task: AgentExecutionTask;
  context?: string;
  restrictions?: string[];
  timeoutMs?: number;
  maxTurns?: number;
}

export interface AgentExecutionEvidence {
  type: string;
  toolName?: string;
  description?: string;
  ok?: boolean;
  [key: string]: unknown;
}

export interface AgentExecutionResult {
  executionId: string;
  sessionId?: string;
  text: string;
  adapter: string;
  usage?: Record<string, unknown>;
  durationMs: number;
  stopReason?: string;
  subtype?: string;
  evidence?: AgentExecutionEvidence[];
}

/**
 * Interface abstrata de execução. Permite trocar Command Code por OpenCode ou
 * outro motor sem alterar o restante do AI Company OS.
 */
export interface AgentExecutionAdapter {
  readonly name: string;
  execute(
    request: AgentExecutionRequest
  ): Promise<Result<AgentExecutionResult, Error>>;
  cancel?(executionId: string): boolean;
  close?(): Promise<void>;
  describe?(): {
    name: string;
    model?: string;
    available?: boolean;
    command?: string;
    detail?: string;
  };
}

/** Alias mantido por compatibilidade com a Ordem 002. */
export type AgentExecutor = AgentExecutionAdapter;
