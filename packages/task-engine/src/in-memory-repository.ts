/**
 * @ai-company-os/task-engine/in-memory-repository
 */

import { randomUUID } from "node:crypto";
import type {
  Task,
  TaskExecution,
  TaskHistoryEntry,
  TaskMessage,
  TaskRepository,
} from "./types.js";

export class InMemoryTaskRepository implements TaskRepository {
  private tasks = new Map<string, Task>();
  private executions = new Map<string, TaskExecution>();
  private history: TaskHistoryEntry[] = [];
  private messages: TaskMessage[] = [];

  async list(): Promise<Task[]> {
    return Array.from(this.tasks.values()).sort((a, b) =>
      b.createdAt.localeCompare(a.createdAt)
    );
  }

  async get(id: string): Promise<Task | undefined> {
    const task = this.tasks.get(id);
    return task ? clone(task) : undefined;
  }

  async findByIdempotencyKey(key: string): Promise<Task | undefined> {
    for (const task of this.tasks.values()) {
      if (task.idempotencyKey === key) return clone(task);
    }
    return undefined;
  }

  async create(task: Task): Promise<Task> {
    this.tasks.set(task.id, clone(task));
    return clone(task);
  }

  async update(
    id: string,
    patch: Partial<Omit<Task, "id" | "createdAt">> & { updatedAt: string }
  ): Promise<Task | undefined> {
    const current = this.tasks.get(id);
    if (!current) return undefined;
    const updated: Task = {
      ...current,
      ...patch,
      id: current.id,
      createdAt: current.createdAt,
      updatedAt: patch.updatedAt,
    };
    this.tasks.set(id, clone(updated));
    return clone(updated);
  }

  async addHistory(
    entry: Omit<TaskHistoryEntry, "id" | "createdAt"> & { createdAt?: string }
  ): Promise<TaskHistoryEntry> {
    const full: TaskHistoryEntry = {
      ...entry,
      id: `thist_${randomUUID().replace(/-/g, "").slice(0, 12)}`,
      createdAt: entry.createdAt ?? new Date().toISOString(),
    };
    this.history.push(full);
    return full;
  }

  async listHistory(taskId: string): Promise<TaskHistoryEntry[]> {
    return this.history
      .filter((h) => h.taskId === taskId)
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  }

  async listExecutions(taskId: string): Promise<TaskExecution[]> {
    return Array.from(this.executions.values())
      .filter((e) => e.taskId === taskId)
      .sort((a, b) => b.startedAt.localeCompare(a.startedAt));
  }

  async createExecution(execution: TaskExecution): Promise<TaskExecution> {
    this.executions.set(execution.id, { ...execution });
    return { ...execution };
  }

  async updateExecution(
    id: string,
    patch: Partial<Omit<TaskExecution, "id" | "taskId" | "startedAt">>
  ): Promise<TaskExecution | undefined> {
    const current = this.executions.get(id);
    if (!current) return undefined;
    const updated: TaskExecution = { ...current, ...patch };
    this.executions.set(id, updated);
    return { ...updated };
  }

  async listMessages(taskId: string): Promise<TaskMessage[]> {
    return this.messages
      .filter((m) => m.taskId === taskId)
      .sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  }

  async createMessage(message: TaskMessage): Promise<TaskMessage> {
    this.messages.push({ ...message });
    return { ...message };
  }
}

function clone(task: Task): Task {
  return {
    ...task,
    evidence: [...task.evidence],
    dependencies: [...task.dependencies],
  };
}
