/**
 * @ai-company-os/task-engine/types
 * Tipos e portas do motor de tarefas, delegação e comunicação.
 */

import type { Agent, MemoryScope } from "@ai-company-os/agent-core";
import type { Result } from "@ai-company-os/shared";

export type TaskStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "blocked"
  | "cancelled";

export type TaskPriority = "low" | "medium" | "high" | "critical";

export interface TaskEvidence {
  type: string;
  toolName?: string;
  description?: string;
  ok?: boolean;
  [key: string]: unknown;
}

export interface Task {
  id: string;
  title: string;
  description?: string;
  objective?: string;
  expectedFormat?: string;
  requestedBy: string;
  agentId: string | null;
  priority: TaskPriority;
  status: TaskStatus;
  result?: string;
  error?: string;
  evidence: TaskEvidence[];
  parentId: string | null;
  rootId: string | null;
  depth: number;
  attempts: number;
  maxAttempts: number;
  idempotencyKey: string | null;
  dependencies: string[];
  deadline?: string;
  createdAt: string;
  updatedAt: string;
}

export interface CreateTaskInput {
  title: string;
  description?: string;
  objective?: string;
  expectedFormat?: string;
  requestedBy?: string;
  agentId: string | null;
  priority?: TaskPriority;
  parentId?: string | null;
  dependencies?: string[];
  idempotencyKey?: string | null;
  maxAttempts?: number;
  deadline?: string;
}

export interface TaskExecution {
  id: string;
  taskId: string;
  agentId: string | null;
  /** Agente/proprietário solicitante da tarefa. */
  requestedBy: string;
  status: TaskStatus;
  startedAt: string;
  completedAt?: string;
  result?: string;
  error?: string;
  sessionId?: string;
  adapter?: string;
  usage?: Record<string, unknown>;
  durationMs?: number;
  stopReason?: string;
  subtype?: string;
  evidence?: TaskEvidence[];
}

export interface TaskHistoryEntry {
  id: string;
  taskId: string;
  event: string;
  actor: string;
  data?: unknown;
  createdAt: string;
}

export type TaskMessageType =
  | "info_request"
  | "progress"
  | "blocker"
  | "result"
  | "review_request"
  | "authorization_request"
  | "decision"
  | "escalation";

export const TASK_MESSAGE_TYPES: readonly TaskMessageType[] = [
  "info_request",
  "progress",
  "blocker",
  "result",
  "review_request",
  "authorization_request",
  "decision",
  "escalation",
] as const;

export interface TaskMessage {
  id: string;
  taskId: string;
  fromAgentId: string;
  toAgentId: string;
  type: TaskMessageType;
  content: string;
  metadata?: Record<string, unknown>;
  createdAt: string;
}

/** Porta de persistência de tarefas, execuções, histórico e mensagens. */
export interface TaskRepository {
  list(): Promise<Task[]>;
  get(id: string): Promise<Task | undefined>;
  findByIdempotencyKey(key: string): Promise<Task | undefined>;
  create(task: Task): Promise<Task>;
  update(
    id: string,
    patch: Partial<Omit<Task, "id" | "createdAt">> & { updatedAt: string }
  ): Promise<Task | undefined>;
  addHistory(
    entry: Omit<TaskHistoryEntry, "id" | "createdAt"> & { createdAt?: string }
  ): Promise<TaskHistoryEntry>;
  listHistory(taskId: string): Promise<TaskHistoryEntry[]>;
  listExecutions(taskId: string): Promise<TaskExecution[]>;
  createExecution(execution: TaskExecution): Promise<TaskExecution>;
  updateExecution(
    id: string,
    patch: Partial<Omit<TaskExecution, "id" | "taskId" | "startedAt">>
  ): Promise<TaskExecution | undefined>;
  listMessages(taskId: string): Promise<TaskMessage[]>;
  createMessage(message: TaskMessage): Promise<TaskMessage>;
}

/** Porta de acesso ao agent-core. */
export interface AgentPorts {
  getAgent(id: string): Promise<Agent | undefined>;
  startAgent(id: string): Promise<Result<Agent, Error>>;
  stopAgent?(id: string): Promise<Result<Agent, Error>>;
  executeTask?(
    agentId: string,
    task: {
      id: string;
      title: string;
      description?: string;
      objective?: string;
      expectedFormat?: string;
    },
    options?: {
      executionId?: string;
      context?: string;
      timeoutMs?: number;
      maxTurns?: number;
      model?: { provider?: string; model?: string };
    }
  ): Promise<
    Result<
      {
        executionId: string;
        sessionId?: string;
        text: string;
        adapter: string;
        usage?: Record<string, unknown>;
        durationMs: number;
        stopReason?: string;
        subtype?: string;
        evidence?: TaskEvidence[];
      },
      Error
    >
  >;
  executePrompt?(
    agentId: string,
    prompt: string,
    model?: { provider: string; model: string; variant?: string }
  ): Promise<
    Result<{ sessionId: string; messageId: string; text: string }, Error>
  >;
  cancelExecution?(executionId: string): boolean;
  setStatus?(
    id: string,
    status: "IDLE" | "WORKING" | "WAITING" | "REVIEW" | "ERROR",
    actor?: string
  ): Promise<Result<Agent, Error>>;
}

/** Porta de consulta à memória vetorial. */
export interface MemoryPort {
  search(input: {
    agentId: string;
    query: string;
    limit?: number;
    scopes?: MemoryScope[];
    department?: string;
    projectId?: string;
  }): Promise<
    Array<{
      id: string;
      agentId: string;
      content: string;
      similarity: number;
      createdAt: string;
    }>
  >;
}

/** Porta de resolução de modelo. */
export interface ModelRouterPort {
  resolveRouteForAgent(
    agent: Agent,
    overrides?: Record<string, unknown>
  ): Promise<{ config?: unknown; reason?: string } | null>;
}
