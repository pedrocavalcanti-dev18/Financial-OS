/**
 * Implementação PostgreSQL de TaskRepository (Ordem 003):
 * tarefas, execuções, histórico e mensagens.
 */

import type { Pool } from "pg";
import type {
  Task,
  TaskEvidence,
  TaskExecution,
  TaskHistoryEntry,
  TaskMessage,
  TaskMessageType,
  TaskPriority,
  TaskRepository,
  TaskStatus,
} from "@ai-company-os/task-engine";

interface TaskRow {
  id: string;
  title: string;
  description: string | null;
  objective: string | null;
  expected_format: string | null;
  requested_by: string;
  agent_id: string | null;
  priority: TaskPriority;
  status: TaskStatus;
  result: string | null;
  error: string | null;
  evidence: TaskEvidence[] | string | null;
  parent_id: string | null;
  root_id: string | null;
  depth: number;
  attempts: number;
  max_attempts: number;
  idempotency_key: string | null;
  dependencies: string[] | string | null;
  deadline: Date | string | null;
  created_at: Date | string;
  updated_at: Date | string;
}

interface ExecutionRow {
  id: string;
  task_id: string;
  agent_id: string | null;
  requested_by: string;
  status: TaskStatus;
  started_at: Date | string;
  completed_at: Date | string | null;
  result: string | null;
  error: string | null;
  session_id: string | null;
  adapter: string | null;
  usage: Record<string, unknown> | string | null;
  duration_ms: number | null;
  stop_reason: string | null;
  subtype: string | null;
  evidence: TaskEvidence[] | string | null;
}

interface HistoryRow {
  id: string;
  task_id: string;
  event: string;
  actor: string;
  data: unknown;
  created_at: Date | string;
}

interface MessageRow {
  id: string;
  task_id: string;
  from_agent_id: string;
  to_agent_id: string;
  type: TaskMessageType;
  content: string;
  metadata: Record<string, unknown> | string | null;
  created_at: Date | string;
}

function toIso(value: Date | string): string {
  return value instanceof Date
    ? value.toISOString()
    : new Date(value).toISOString();
}

function parseJson<T>(value: T | string | null, fallback: T): T {
  if (value === null || value === undefined) return fallback;
  if (typeof value === "string") {
    try {
      return JSON.parse(value) as T;
    } catch {
      return fallback;
    }
  }
  return value;
}

function j(value: unknown): string {
  return JSON.stringify(value);
}

function mapTask(row: TaskRow): Task {
  return {
    id: row.id,
    title: row.title,
    ...(row.description ? { description: row.description } : {}),
    ...(row.objective ? { objective: row.objective } : {}),
    ...(row.expected_format ? { expectedFormat: row.expected_format } : {}),
    requestedBy: row.requested_by,
    agentId: row.agent_id,
    priority: row.priority,
    status: row.status,
    ...(row.result ? { result: row.result } : {}),
    ...(row.error ? { error: row.error } : {}),
    evidence: parseJson<TaskEvidence[]>(row.evidence, []),
    parentId: row.parent_id,
    rootId: row.root_id,
    depth: row.depth,
    attempts: row.attempts,
    maxAttempts: row.max_attempts,
    idempotencyKey: row.idempotency_key,
    dependencies: parseJson<string[]>(row.dependencies, []),
    ...(row.deadline ? { deadline: toIso(row.deadline) } : {}),
    createdAt: toIso(row.created_at),
    updatedAt: toIso(row.updated_at),
  };
}

function mapExecution(row: ExecutionRow): TaskExecution {
  return {
    id: row.id,
    taskId: row.task_id,
    agentId: row.agent_id,
    requestedBy: row.requested_by ?? "owner",
    status: row.status,
    startedAt: toIso(row.started_at),
    ...(row.completed_at ? { completedAt: toIso(row.completed_at) } : {}),
    ...(row.result ? { result: row.result } : {}),
    ...(row.error ? { error: row.error } : {}),
    ...(row.session_id ? { sessionId: row.session_id } : {}),
    ...(row.adapter ? { adapter: row.adapter } : {}),
    ...(row.usage
      ? { usage: parseJson<Record<string, unknown>>(row.usage, {}) }
      : {}),
    ...(row.duration_ms !== null && row.duration_ms !== undefined
      ? { durationMs: row.duration_ms }
      : {}),
    ...(row.stop_reason ? { stopReason: row.stop_reason } : {}),
    ...(row.subtype ? { subtype: row.subtype } : {}),
    evidence: parseJson<TaskEvidence[]>(row.evidence, []),
  };
}

function mapHistory(row: HistoryRow): TaskHistoryEntry {
  return {
    id: row.id,
    taskId: row.task_id,
    event: row.event,
    actor: row.actor,
    ...(row.data !== null && row.data !== undefined ? { data: row.data } : {}),
    createdAt: toIso(row.created_at),
  };
}

function mapMessage(row: MessageRow): TaskMessage {
  return {
    id: row.id,
    taskId: row.task_id,
    fromAgentId: row.from_agent_id,
    toAgentId: row.to_agent_id,
    type: row.type,
    content: row.content,
    ...(row.metadata
      ? { metadata: parseJson<Record<string, unknown>>(row.metadata, {}) }
      : {}),
    createdAt: toIso(row.created_at),
  };
}

export class PostgresTaskRepository implements TaskRepository {
  constructor(private readonly pool: Pool) {}

  async list(): Promise<Task[]> {
    const result = await this.pool.query<TaskRow>(
      `SELECT * FROM tasks ORDER BY created_at DESC`
    );
    return result.rows.map(mapTask);
  }

  async get(id: string): Promise<Task | undefined> {
    const result = await this.pool.query<TaskRow>(
      `SELECT * FROM tasks WHERE id = $1`,
      [id]
    );
    return result.rows[0] ? mapTask(result.rows[0]) : undefined;
  }

  async findByIdempotencyKey(key: string): Promise<Task | undefined> {
    const result = await this.pool.query<TaskRow>(
      `SELECT * FROM tasks WHERE idempotency_key = $1`,
      [key]
    );
    return result.rows[0] ? mapTask(result.rows[0]) : undefined;
  }

  async create(task: Task): Promise<Task> {
    const result = await this.pool.query<TaskRow>(
      `INSERT INTO tasks (
         id, title, description, objective, expected_format, requested_by,
         agent_id, priority, status, result, error, evidence, parent_id,
         root_id, depth, attempts, max_attempts, idempotency_key,
         dependencies, deadline, created_at, updated_at
       ) VALUES (
         $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11,
         $12::jsonb, $13, $14, $15, $16, $17, $18, $19::jsonb, $20, $21, $22
       ) RETURNING *`,
      [
        task.id,
        task.title,
        task.description ?? null,
        task.objective ?? null,
        task.expectedFormat ?? null,
        task.requestedBy,
        task.agentId,
        task.priority,
        task.status,
        task.result ?? null,
        task.error ?? null,
        j(task.evidence),
        task.parentId,
        task.rootId,
        task.depth,
        task.attempts,
        task.maxAttempts,
        task.idempotencyKey,
        j(task.dependencies),
        task.deadline ?? null,
        task.createdAt,
        task.updatedAt,
      ]
    );
    return mapTask(result.rows[0]);
  }

  async update(
    id: string,
    patch: Partial<Omit<Task, "id" | "createdAt">> & { updatedAt: string }
  ): Promise<Task | undefined> {
    const fields: string[] = [];
    const values: unknown[] = [];
    let index = 1;
    const set = (column: string, value: unknown, cast?: string) => {
      fields.push(`${column} = $${index++}${cast ?? ""}`);
      values.push(value);
    };

    if (patch.title !== undefined) set("title", patch.title);
    if (patch.description !== undefined) set("description", patch.description);
    if (patch.objective !== undefined) set("objective", patch.objective);
    if (patch.expectedFormat !== undefined)
      set("expected_format", patch.expectedFormat);
    if (patch.requestedBy !== undefined)
      set("requested_by", patch.requestedBy);
    if (patch.agentId !== undefined) set("agent_id", patch.agentId);
    if (patch.priority !== undefined) set("priority", patch.priority);
    if (patch.status !== undefined) set("status", patch.status);
    if (patch.result !== undefined) set("result", patch.result);
    if (patch.error !== undefined) set("error", patch.error);
    if (patch.evidence !== undefined)
      set("evidence", j(patch.evidence), "::jsonb");
    if (patch.parentId !== undefined) set("parent_id", patch.parentId);
    if (patch.rootId !== undefined) set("root_id", patch.rootId);
    if (patch.depth !== undefined) set("depth", patch.depth);
    if (patch.attempts !== undefined) set("attempts", patch.attempts);
    if (patch.maxAttempts !== undefined)
      set("max_attempts", patch.maxAttempts);
    if (patch.idempotencyKey !== undefined)
      set("idempotency_key", patch.idempotencyKey);
    if (patch.dependencies !== undefined)
      set("dependencies", j(patch.dependencies), "::jsonb");
    if (patch.deadline !== undefined) set("deadline", patch.deadline);
    set("updated_at", patch.updatedAt);

    values.push(id);
    const result = await this.pool.query<TaskRow>(
      `UPDATE tasks SET ${fields.join(", ")} WHERE id = $${index} RETURNING *`,
      values
    );
    return result.rows[0] ? mapTask(result.rows[0]) : undefined;
  }

  async addHistory(
    entry: Omit<TaskHistoryEntry, "id" | "createdAt"> & { createdAt?: string }
  ): Promise<TaskHistoryEntry> {
    const id = `thist_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const result = await this.pool.query<HistoryRow>(
      `INSERT INTO task_history (id, task_id, event, actor, data, created_at)
       VALUES ($1, $2, $3, $4, $5::jsonb, $6)
       RETURNING *`,
      [
        id,
        entry.taskId,
        entry.event,
        entry.actor,
        entry.data !== undefined ? j(entry.data) : null,
        entry.createdAt ?? new Date().toISOString(),
      ]
    );
    return mapHistory(result.rows[0]);
  }

  async listHistory(taskId: string): Promise<TaskHistoryEntry[]> {
    const result = await this.pool.query<HistoryRow>(
      `SELECT * FROM task_history WHERE task_id = $1 ORDER BY created_at DESC`,
      [taskId]
    );
    return result.rows.map(mapHistory);
  }

  async listExecutions(taskId: string): Promise<TaskExecution[]> {
    const result = await this.pool.query<ExecutionRow>(
      `SELECT * FROM task_executions WHERE task_id = $1 ORDER BY started_at DESC`,
      [taskId]
    );
    return result.rows.map(mapExecution);
  }

  async createExecution(execution: TaskExecution): Promise<TaskExecution> {
    const result = await this.pool.query<ExecutionRow>(
      `INSERT INTO task_executions (
         id, task_id, agent_id, requested_by, status, started_at, completed_at, result,
         error, session_id, adapter, usage, duration_ms, stop_reason,
         subtype, evidence
       ) VALUES (
         $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12::jsonb, $13, $14, $15, $16::jsonb
       ) RETURNING *`,
      [
        execution.id,
        execution.taskId,
        execution.agentId,
        execution.requestedBy,
        execution.status,
        execution.startedAt,
        execution.completedAt ?? null,
        execution.result ?? null,
        execution.error ?? null,
        execution.sessionId ?? null,
        execution.adapter ?? null,
        execution.usage ? j(execution.usage) : null,
        execution.durationMs ?? null,
        execution.stopReason ?? null,
        execution.subtype ?? null,
        j(execution.evidence ?? []),
      ]
    );
    return mapExecution(result.rows[0]);
  }

  async updateExecution(
    id: string,
    patch: Partial<Omit<TaskExecution, "id" | "taskId" | "startedAt">>
  ): Promise<TaskExecution | undefined> {
    const fields: string[] = [];
    const values: unknown[] = [];
    let index = 1;
    const set = (column: string, value: unknown, cast?: string) => {
      fields.push(`${column} = $${index++}${cast ?? ""}`);
      values.push(value);
    };

    if (patch.status !== undefined) set("status", patch.status);
    if (patch.completedAt !== undefined) set("completed_at", patch.completedAt);
    if (patch.result !== undefined) set("result", patch.result);
    if (patch.error !== undefined) set("error", patch.error);
    if (patch.sessionId !== undefined) set("session_id", patch.sessionId);
    if (patch.adapter !== undefined) set("adapter", patch.adapter);
    if (patch.usage !== undefined)
      set("usage", j(patch.usage), "::jsonb");
    if (patch.durationMs !== undefined) set("duration_ms", patch.durationMs);
    if (patch.stopReason !== undefined) set("stop_reason", patch.stopReason);
    if (patch.subtype !== undefined) set("subtype", patch.subtype);
    if (patch.evidence !== undefined)
      set("evidence", j(patch.evidence), "::jsonb");

    if (fields.length === 0) {
      const current = await this.pool.query<ExecutionRow>(
        `SELECT * FROM task_executions WHERE id = $1`,
        [id]
      );
      return current.rows[0] ? mapExecution(current.rows[0]) : undefined;
    }

    values.push(id);
    const result = await this.pool.query<ExecutionRow>(
      `UPDATE task_executions SET ${fields.join(", ")} WHERE id = $${index} RETURNING *`,
      values
    );
    return result.rows[0] ? mapExecution(result.rows[0]) : undefined;
  }

  async listMessages(taskId: string): Promise<TaskMessage[]> {
    const result = await this.pool.query<MessageRow>(
      `SELECT * FROM agent_messages WHERE task_id = $1 ORDER BY created_at ASC`,
      [taskId]
    );
    return result.rows.map(mapMessage);
  }

  async createMessage(message: TaskMessage): Promise<TaskMessage> {
    const result = await this.pool.query<MessageRow>(
      `INSERT INTO agent_messages
         (id, task_id, from_agent_id, to_agent_id, type, content, metadata, created_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8)
       RETURNING *`,
      [
        message.id,
        message.taskId,
        message.fromAgentId,
        message.toAgentId,
        message.type,
        message.content,
        message.metadata ? j(message.metadata) : null,
        message.createdAt,
      ]
    );
    return mapMessage(result.rows[0]);
  }
}
