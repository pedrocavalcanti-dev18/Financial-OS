/**
 * @ai-company-os/task-engine/engine
 * Motor de tarefas com delegação, dependências, idempotência, retries,
 * cancelamento, recuperação e comunicação vinculada à tarefa.
 */

import { randomUUID } from "node:crypto";
import { ok, err, type Result } from "@ai-company-os/shared";
import type { Agent, MemoryScope } from "@ai-company-os/agent-core";
import type {
  AgentPorts,
  CreateTaskInput,
  MemoryPort,
  ModelRouterPort,
  Task,
  TaskEvidence,
  TaskExecution,
  TaskHistoryEntry,
  TaskMessage,
  TaskMessageType,
  TaskPriority,
  TaskRepository,
  TaskStatus,
} from "./types.js";
import { TASK_MESSAGE_TYPES } from "./types.js";

export interface TaskEngineLimits {
  maxDepth: number;
  maxAttempts: number;
  maxMessagesPerTask: number;
  defaultTimeoutMs: number;
}

export interface TaskEngineDeps {
  tasks: TaskRepository;
  agents: AgentPorts;
  memory?: MemoryPort;
  modelRouter?: ModelRouterPort;
  limits?: Partial<TaskEngineLimits>;
  now?: () => Date;
  newId?: () => string;
}

const DEFAULT_LIMITS: TaskEngineLimits = {
  maxDepth: 3,
  maxAttempts: 2,
  maxMessagesPerTask: 20,
  defaultTimeoutMs: 180_000,
};

function detectCycle(adjacency: Map<string, string[]>, start: string): boolean {
  const visiting = new Set<string>();
  const visited = new Set<string>();
  const dfs = (node: string): boolean => {
    if (visiting.has(node)) return true;
    if (visited.has(node)) return false;
    visiting.add(node);
    for (const next of adjacency.get(node) ?? []) {
      if (dfs(next)) return true;
    }
    visiting.delete(node);
    visited.add(node);
    return false;
  };
  return dfs(start);
}

/** Executa `fn` sobre itens respeitando limite de concorrência. */
export async function mapWithConcurrency<T, R>(
  items: T[],
  limit: number,
  fn: (item: T, index: number) => Promise<R>
): Promise<R[]> {
  const results = new Array<R>(items.length);
  let nextIndex = 0;
  const workers = Array.from(
    { length: Math.max(1, Math.min(limit, items.length || 1)) },
    async () => {
      while (true) {
        const index = nextIndex;
        nextIndex += 1;
        if (index >= items.length) return;
        results[index] = await fn(items[index], index);
      }
    }
  );
  await Promise.all(workers);
  return results;
}

export class TaskEngine {
  private readonly limits: TaskEngineLimits;
  private readonly now: () => Date;
  private readonly newId: () => string;
  private readonly activeExecutions = new Map<string, string>();
  private readonly cancelledTasks = new Set<string>();

  constructor(private readonly deps: TaskEngineDeps) {
    this.limits = { ...DEFAULT_LIMITS, ...(deps.limits ?? {}) };
    this.now = deps.now ?? (() => new Date());
    this.newId =
      deps.newId ??
      (() => `task_${randomUUID().replace(/-/g, "").slice(0, 12)}`);
  }

  private nowIso(): string {
    return this.now().toISOString();
  }

  private newExecutionId(): string {
    return `exec_${randomUUID().replace(/-/g, "").slice(0, 12)}`;
  }

  async listTasks(): Promise<Task[]> {
    return this.deps.tasks.list();
  }

  async getTask(id: string): Promise<Task | undefined> {
    return this.deps.tasks.get(id);
  }

  async listExecutions(taskId: string): Promise<TaskExecution[]> {
    return this.deps.tasks.listExecutions(taskId);
  }

  async listHistory(taskId: string): Promise<TaskHistoryEntry[]> {
    return this.deps.tasks.listHistory(taskId);
  }

  async listMessages(taskId: string): Promise<TaskMessage[]> {
    return this.deps.tasks.listMessages(taskId);
  }

  async listTasksByRoot(rootId: string): Promise<Task[]> {
    const all = await this.deps.tasks.list();
    return all.filter((t) => t.id === rootId || t.rootId === rootId);
  }

  private async history(
    taskId: string,
    event: string,
    actor: string,
    data?: unknown
  ): Promise<void> {
    await this.deps.tasks.addHistory({
      taskId,
      event,
      actor,
      ...(data !== undefined ? { data } : {}),
      createdAt: this.nowIso(),
    });
  }

  async createTask(input: CreateTaskInput): Promise<Result<Task, Error>> {
    const title = input.title?.trim();
    if (!title) return err(new Error("Título da tarefa é obrigatório"));

    if (input.idempotencyKey) {
      const existing = await this.deps.tasks.findByIdempotencyKey(
        input.idempotencyKey
      );
      if (existing) return ok(existing);
    }

    let agent: Agent | undefined;
    if (input.agentId) {
      agent = await this.deps.agents.getAgent(input.agentId);
      if (!agent) {
        return err(new Error(`Agente não encontrado: ${input.agentId}`));
      }
      if (agent.status === "DISABLED") {
        return err(
          new Error(
            `Agente desativado: ${agent.id} não pode receber novas tarefas`
          )
        );
      }
    }

    const parent = input.parentId
      ? await this.deps.tasks.get(input.parentId)
      : undefined;
    if (input.parentId && !parent) {
      return err(new Error(`Tarefa pai não encontrada: ${input.parentId}`));
    }

    const depth = parent ? parent.depth + 1 : 0;
    if (depth > this.limits.maxDepth) {
      return err(
        new Error(
          `Limite de profundidade de delegação excedido (máx. ${this.limits.maxDepth})`
        )
      );
    }

    if (parent?.agentId && input.agentId && input.agentId !== parent.agentId) {
      const allowed = agent?.reportsTo === parent.agentId;
      if (!allowed) {
        return err(
          new Error(
            `Delegação não autorizada: ${input.agentId} não é subordinado de ${parent.agentId}`
          )
        );
      }
    }

    const dependencies = Array.from(new Set(input.dependencies ?? []));
    for (const depId of dependencies) {
      if (!(await this.deps.tasks.get(depId))) {
        return err(new Error(`Dependência não encontrada: ${depId}`));
      }
    }

    const id = this.newId();
    const now = this.nowIso();
    const priority: TaskPriority = input.priority ?? "medium";
    const task: Task = {
      id,
      title,
      ...(input.description ? { description: input.description } : {}),
      ...(input.objective ? { objective: input.objective } : {}),
      ...(input.expectedFormat ? { expectedFormat: input.expectedFormat } : {}),
      requestedBy: input.requestedBy ?? "owner",
      agentId: input.agentId ?? null,
      priority,
      status: "pending",
      evidence: [],
      parentId: parent?.id ?? null,
      rootId: parent ? (parent.rootId ?? parent.id) : id,
      depth,
      attempts: 0,
      maxAttempts:
        input.maxAttempts ?? agent?.limits.maxAttempts ?? this.limits.maxAttempts,
      idempotencyKey: input.idempotencyKey ?? null,
      dependencies,
      ...(input.deadline ? { deadline: input.deadline } : {}),
      createdAt: now,
      updatedAt: now,
    };

    const created = await this.deps.tasks.create(task);
    await this.history(id, "created", input.requestedBy ?? "owner", {
      agentId: task.agentId,
      parentId: task.parentId,
      depth,
      priority,
    });
    return ok(created);
  }

  async createSubtask(
    parentId: string,
    input: Omit<CreateTaskInput, "parentId">
  ): Promise<Result<Task, Error>> {
    const parent = await this.deps.tasks.get(parentId);
    if (!parent) {
      return err(new Error(`Tarefa pai não encontrada: ${parentId}`));
    }
    return this.createTask({
      ...input,
      parentId,
      requestedBy: input.requestedBy ?? parent.agentId ?? "owner",
    });
  }

  async setDependencies(
    taskId: string,
    dependencyIds: string[],
    actor = "owner"
  ): Promise<Result<Task, Error>> {
    const task = await this.deps.tasks.get(taskId);
    if (!task) return err(new Error(`Tarefa não encontrada: ${taskId}`));

    const deps = Array.from(new Set(dependencyIds));
    if (deps.includes(taskId)) {
      return err(new Error("Tarefa não pode depender de si mesma"));
    }
    for (const depId of deps) {
      if (!(await this.deps.tasks.get(depId))) {
        return err(new Error(`Dependência não encontrada: ${depId}`));
      }
    }

    const all = await this.deps.tasks.list();
    const adjacency = new Map<string, string[]>();
    for (const t of all) adjacency.set(t.id, [...t.dependencies]);
    adjacency.set(taskId, deps);
    if (detectCycle(adjacency, taskId)) {
      return err(new Error("Ciclo detectado nas dependências da tarefa"));
    }

    const updated = await this.deps.tasks.update(taskId, {
      dependencies: deps,
      updatedAt: this.nowIso(),
    });
    if (!updated) return err(new Error(`Tarefa não encontrada: ${taskId}`));
    await this.history(taskId, "dependencies_updated", actor, { deps });
    return ok(updated);
  }

  private async failWithoutAgent(
    task: Task,
    message: string
  ): Promise<Result<TaskExecution, Error>> {
    const now = this.nowIso();
    await this.deps.tasks.update(task.id, {
      status: "failed",
      error: message,
      updatedAt: now,
    });
    const execution: TaskExecution = {
      id: this.newExecutionId(),
      taskId: task.id,
      agentId: null,
      requestedBy: task.requestedBy,
      status: "failed",
      startedAt: now,
      completedAt: now,
      error: message,
    };
    await this.deps.tasks.createExecution(execution);
    await this.history(task.id, "failed", "system", { error: message });
    return err(new Error(message));
  }

  private async notifyFailure(
    task: Task,
    agent: Agent,
    message: string
  ): Promise<void> {
    await this.storeSystemMessage(
      task.id,
      "system",
      agent.id,
      "blocker",
      `Tarefa "${task.title}" falhou: ${message}`
    );
    if (agent.reportsTo) {
      await this.storeSystemMessage(
        task.id,
        "system",
        agent.reportsTo,
        "escalation",
        `Escalonamento: ${agent.id} falhou na tarefa "${task.title}": ${message}`
      );
    }
  }

  private async storeSystemMessage(
    taskId: string,
    fromAgentId: string,
    toAgentId: string,
    type: TaskMessageType,
    content: string,
    metadata?: Record<string, unknown>
  ): Promise<TaskMessage> {
    return this.deps.tasks.createMessage({
      id: `tmsg_${randomUUID().replace(/-/g, "").slice(0, 12)}`,
      taskId,
      fromAgentId,
      toAgentId,
      type,
      content,
      ...(metadata ? { metadata } : {}),
      createdAt: this.nowIso(),
    });
  }

  async executeTask(
    taskId: string,
    options: {
      context?: string;
      timeoutMs?: number;
      maxTurns?: number;
    } = {}
  ): Promise<Result<TaskExecution, Error>> {
    const task = await this.deps.tasks.get(taskId);
    if (!task) return err(new Error(`Tarefa não encontrada: ${taskId}`));
    if (task.status !== "pending") {
      return err(
        new Error(`Tarefa já está ${task.status}; não pode ser executada`)
      );
    }
    if (!task.agentId) {
      return this.failWithoutAgent(
        task,
        "Tarefa sem agente atribuído; não pode ser executada"
      );
    }

    const agentId = task.agentId;
    const agent = await this.deps.agents.getAgent(agentId);
    if (!agent) {
      return this.failWithoutAgent(task, `Agente não encontrado: ${agentId}`);
    }

    const startResult = await this.deps.agents.startAgent(agentId);
    if (!startResult.ok) {
      return this.failWithoutAgent(
        task,
        `Falha ao iniciar agente ${agentId}: ${startResult.error.message}`
      );
    }

    const startedAt = this.nowIso();
    await this.deps.tasks.update(taskId, {
      status: "running",
      updatedAt: startedAt,
    });
    await this.history(taskId, "started", agentId);

    // Roteamento de modelo (opcional)
    let modelOverride: { provider?: string; model?: string } | undefined;
    if (this.deps.modelRouter) {
      try {
        const selection = await this.deps.modelRouter.resolveRouteForAgent(agent);
        const config = selection?.config as
          | { provider?: unknown; model?: unknown }
          | undefined;
        if (
          typeof config?.model === "string" &&
          typeof config?.provider === "string"
        ) {
          modelOverride = { provider: config.provider, model: config.model };
        }
      } catch {
        // roteamento não é obrigatório
      }
    }

    // Contexto de memória conforme permissões do agente
    let memoryContext = "";
    if (this.deps.memory) {
      try {
        const scopes = (agent.memoryScopes ?? ["individual"]) as MemoryScope[];
        const results = await this.deps.memory.search({
          agentId,
          query: task.title,
          limit: 3,
          scopes,
          department: agent.department,
        });
        if (results.length > 0) {
          memoryContext = `Memórias relevantes:\n${results
            .map((r) => `- ${r.content}`)
            .join("\n")}`;
        }
      } catch {
        // memória indisponível não impede a execução
      }
    }

    const maxAttempts = Math.max(1, task.maxAttempts || this.limits.maxAttempts);
    let lastError = "Falha desconhecida";
    let lastExecution: TaskExecution | undefined;

    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      if (this.cancelledTasks.has(taskId)) {
        break;
      }
      const attemptNow = this.nowIso();
      await this.deps.tasks.update(taskId, {
        attempts: attempt,
        status: "running",
        updatedAt: attemptNow,
      });
      await this.history(taskId, "attempt_started", "system", { attempt });

      const executionId = this.newExecutionId();
      this.activeExecutions.set(taskId, executionId);
      const execution: TaskExecution = {
        id: executionId,
        taskId,
        agentId,
        requestedBy: task.requestedBy,
        status: "running",
        startedAt: attemptNow,
      };
      await this.deps.tasks.createExecution(execution);
      lastExecution = execution;

      const contextParts = [memoryContext, options.context ?? ""]
        .filter(Boolean)
        .join("\n\n");

      const result = await this.executeAgent(agentId, task, {
        executionId,
        context: contextParts || undefined,
        timeoutMs: options.timeoutMs ?? agent.limits.timeoutMs ?? this.limits.defaultTimeoutMs,
        maxTurns: options.maxTurns ?? agent.limits.maxTurns,
        model: modelOverride,
      });
      this.activeExecutions.delete(taskId);

      if (result.ok) {
        const value = result.value as {
          executionId?: string;
          sessionId?: string;
          text: string;
          adapter?: string;
          usage?: Record<string, unknown>;
          durationMs?: number;
          stopReason?: string;
          subtype?: string;
          evidence?: TaskEvidence[];
        };
        const completedAt = this.nowIso();
        const evidence = [
          ...task.evidence,
          ...((value.evidence ?? []) as TaskEvidence[]),
        ];
        await this.deps.tasks.update(taskId, {
          status: "completed",
          result: value.text,
          evidence,
          updatedAt: completedAt,
        });
        const updatedExecution =
          (await this.deps.tasks.updateExecution(executionId, {
            status: "completed",
            completedAt,
            result: value.text,
            ...(value.sessionId ? { sessionId: value.sessionId } : {}),
            adapter: value.adapter ?? "unknown",
            ...(value.usage ? { usage: value.usage } : {}),
            durationMs: value.durationMs ?? 0,
            ...(value.stopReason ? { stopReason: value.stopReason } : {}),
            ...(value.subtype ? { subtype: value.subtype } : {}),
            evidence,
          })) ?? execution;
        await this.history(taskId, "completed", agentId, {
          attempts: attempt,
          adapter: value.adapter,
        });
        return ok(updatedExecution);
      }

      lastError = result.error.message;
      const completedAt = this.nowIso();
      const wasCancelled =
        this.cancelledTasks.has(taskId) ||
        (await this.deps.tasks.get(taskId))?.status === "cancelled";

      await this.deps.tasks.updateExecution(executionId, {
        status: wasCancelled ? "cancelled" : "failed",
        completedAt,
        error: lastError,
      });

      if (wasCancelled) {
        this.cancelledTasks.delete(taskId);
        await this.deps.tasks.update(taskId, {
          status: "cancelled",
          error: lastError,
          updatedAt: completedAt,
        });
        await this.history(taskId, "cancelled", "system", { error: lastError });
        return err(new Error(lastError));
      }

      await this.history(taskId, "attempt_failed", agentId, {
        attempt,
        error: lastError,
      });

      if (attempt >= maxAttempts) break;
    }

    if (this.cancelledTasks.has(taskId)) {
      this.cancelledTasks.delete(taskId);
      const now = this.nowIso();
      await this.deps.tasks.update(taskId, {
        status: "cancelled",
        error: "Execução cancelada",
        updatedAt: now,
      });
      await this.history(taskId, "cancelled", "system", {
        error: "Execução cancelada",
      });
      return err(new Error("Execução cancelada"));
    }

    const failedAt = this.nowIso();
    await this.deps.tasks.update(taskId, {
      status: "failed",
      error: lastError,
      updatedAt: failedAt,
    });
    await this.history(taskId, "failed", agentId, {
      attempts: maxAttempts,
      error: lastError,
    });
    await this.notifyFailure(task, agent, lastError);

    if (lastExecution) {
      const refreshed = await this.deps.tasks
        .listExecutions(taskId)
        .then((list) => list.find((e) => e.id === lastExecution!.id));
      return err(new Error(lastError));
    }
    return err(new Error(lastError));
  }

  private async executeAgent(
    agentId: string,
    task: Task,
    options: {
      executionId: string;
      context?: string;
      timeoutMs: number;
      maxTurns?: number;
      model?: { provider?: string; model?: string };
    }
  ): Promise<Result<{ text: string; [key: string]: unknown }, Error>> {
    if (this.deps.agents.executeTask) {
      const result = await this.deps.agents.executeTask(
        agentId,
        {
          id: task.id,
          title: task.title,
          description: task.description,
          objective: task.objective,
          expectedFormat: task.expectedFormat,
        },
        {
          executionId: options.executionId,
          context: options.context,
          timeoutMs: options.timeoutMs,
          maxTurns: options.maxTurns,
          model: options.model,
        }
      );
      if (!result.ok) return result;
      return ok({ ...result.value, text: result.value.text });
    }

    if (this.deps.agents.executePrompt) {
      const prompt = [
        task.title,
        task.description ?? "",
        options.context ?? "",
      ]
        .filter(Boolean)
        .join("\n\n");
      const result = await this.deps.agents.executePrompt(
        agentId,
        prompt,
        options.model?.model && options.model.provider
          ? { provider: options.model.provider, model: options.model.model }
          : undefined
      );
      if (!result.ok) return result;
      return ok({
        executionId: options.executionId,
        sessionId: result.value.sessionId,
        text: result.value.text,
        adapter: "legacy-port",
        durationMs: 0,
        subtype: "success",
        evidence: [],
      });
    }

    return err(new Error("AgentPorts sem executeTask/executePrompt"));
  }

  async cancelTask(
    taskId: string,
    actor = "owner"
  ): Promise<Result<Task, Error>> {
    const task = await this.deps.tasks.get(taskId);
    if (!task) return err(new Error(`Tarefa não encontrada: ${taskId}`));
    if (task.status === "completed" || task.status === "failed") {
      return err(new Error(`Tarefa já finalizada (${task.status})`));
    }
    if (task.status === "cancelled") return ok(task);

    const activeExecution = this.activeExecutions.get(taskId);
    if (activeExecution) {
      this.cancelledTasks.add(taskId);
      this.deps.agents.cancelExecution?.(activeExecution);
    }
    const now = this.nowIso();
    const updated = await this.deps.tasks.update(taskId, {
      status: "cancelled",
      error: "Cancelada pelo proprietário",
      updatedAt: now,
    });
    await this.history(taskId, "cancelled", actor, {
      activeExecution: activeExecution ?? null,
    });
    return ok(updated ?? { ...task, status: "cancelled" });
  }

  async recoverInterruptedTasks(): Promise<{
    requeued: string[];
    failed: string[];
  }> {
    const all = await this.deps.tasks.list();
    const requeued: string[] = [];
    const failed: string[] = [];

    for (const task of all) {
      if (task.status !== "running") continue;
      const now = this.nowIso();
      if (task.attempts < task.maxAttempts) {
        await this.deps.tasks.update(task.id, {
          status: "pending",
          updatedAt: now,
        });
        await this.history(task.id, "recovered_requeued", "system", {
          attempts: task.attempts,
        });
        requeued.push(task.id);
      } else {
        const message = "Execução interrompida antes de concluir";
        await this.deps.tasks.update(task.id, {
          status: "failed",
          error: message,
          updatedAt: now,
        });
        await this.history(task.id, "recovered_failed", "system", { message });
        failed.push(task.id);
      }
    }
    return { requeued, failed };
  }

  async postMessage(
    taskId: string,
    fromAgentId: string,
    toAgentId: string,
    type: TaskMessageType,
    content: string,
    metadata?: Record<string, unknown>
  ): Promise<Result<TaskMessage, Error>> {
    const task = await this.deps.tasks.get(taskId);
    if (!task) return err(new Error(`Tarefa não encontrada: ${taskId}`));
    if (!TASK_MESSAGE_TYPES.includes(type)) {
      return err(new Error(`Tipo de mensagem inválido: ${type}`));
    }
    if (!content?.trim()) return err(new Error("Mensagem não pode ser vazia"));

    const existing = await this.deps.tasks.listMessages(taskId);
    if (existing.length >= this.limits.maxMessagesPerTask) {
      const sender = await this.deps.agents.getAgent(fromAgentId);
      const superior = sender?.reportsTo ?? "owner";
      await this.storeSystemMessage(
        taskId,
        "system",
        superior,
        "escalation",
        `Limite de mensagens (${this.limits.maxMessagesPerTask}) atingido na tarefa "${task.title}". Escalonado para ${superior}.`
      );
      return err(
        new Error(
          `Limite de mensagens da tarefa atingido (${this.limits.maxMessagesPerTask}); escalonado para ${superior}`
        )
      );
    }

    const message = await this.storeSystemMessage(
      taskId,
      fromAgentId,
      toAgentId,
      type,
      content.trim(),
      metadata
    );
    await this.history(taskId, "message", fromAgentId, { type, toAgentId });
    return ok(message);
  }

  async finalizeTask(
    taskId: string,
    result: string,
    evidence?: TaskEvidence[]
  ): Promise<Result<Task, Error>> {
    const task = await this.deps.tasks.get(taskId);
    if (!task) return err(new Error(`Tarefa não encontrada: ${taskId}`));
    const updated = await this.deps.tasks.update(taskId, {
      status: "completed",
      result,
      ...(evidence ? { evidence: [...task.evidence, ...evidence] } : {}),
      updatedAt: this.nowIso(),
    });
    if (!updated) return err(new Error(`Tarefa não encontrada: ${taskId}`));
    await this.history(taskId, "finalized", "system");
    return ok(updated);
  }

  async setTaskStatus(
    taskId: string,
    status: TaskStatus,
    error?: string,
    actor = "system"
  ): Promise<Result<Task, Error>> {
    const task = await this.deps.tasks.get(taskId);
    if (!task) return err(new Error(`Tarefa não encontrada: ${taskId}`));
    const updated = await this.deps.tasks.update(taskId, {
      status,
      ...(error !== undefined ? { error } : {}),
      updatedAt: this.nowIso(),
    });
    if (!updated) return err(new Error(`Tarefa não encontrada: ${taskId}`));
    await this.history(taskId, `status_${status}`, actor);
    return ok(updated);
  }

  async close(): Promise<void> {
    // Nada a liberar: portas pertencem ao container.
  }
}
