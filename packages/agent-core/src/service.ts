/**
 * @ai-company-os/agent-core/service
 * Registro de agentes (hierarquia, status, instruções versionadas, histórico)
 * e execução de tarefas via AgentExecutionAdapter.
 */

import { randomUUID } from "node:crypto";
import { ok, err, type Result } from "@ai-company-os/shared";
import type {
  Agent,
  AgentEvent,
  AgentExecutionAdapter,
  AgentExecutionRequest,
  AgentExecutionResult,
  AgentExecutionTask,
  AgentHistoryEntry,
  AgentInstructionVersion,
  AgentLevel,
  AgentRepository,
  AgentStatus,
  CreateAgentInput,
  UpdateAgentInput,
} from "./types.js";
import { DEFAULT_AGENT_MODEL, DEFAULT_AGENTS } from "./seed-agents.js";

export interface AgentServiceOptions {
  adapter?: AgentExecutionAdapter;
  now?: () => Date;
  newId?: () => string;
}

const DEFAULT_LIMITS = {
  maxTurns: 25,
  timeoutMs: 180_000,
  maxAttempts: 2,
  maxDepth: 3,
  maxConcurrentTasks: 2,
};

const ID_RE = /^[a-z0-9][a-z0-9_-]{1,60}$/;

export class AgentService {
  private listeners = new Set<(event: AgentEvent) => void>();

  constructor(
    private readonly repo: AgentRepository,
    private readonly options: AgentServiceOptions = {}
  ) {}

  get adapterName(): string {
    return this.options.adapter?.name ?? "none";
  }

  private nowIso(): string {
    return (this.options.now?.() ?? new Date()).toISOString();
  }

  private nextId(): string {
    return (
      this.options.newId?.() ??
      `agent_${randomUUID().replace(/-/g, "").slice(0, 12)}`
    );
  }

  private emit(event: Omit<AgentEvent, "timestamp">): void {
    const full: AgentEvent = { ...event, timestamp: this.nowIso() };
    for (const listener of this.listeners) {
      try {
        listener(full);
      } catch {
        // listener com falha não derruba o serviço
      }
    }
  }

  private async record(
    agentId: string,
    action: string,
    actor: string,
    details?: unknown
  ): Promise<AgentHistoryEntry> {
    return this.repo.addHistory({
      agentId,
      action,
      actor,
      ...(details !== undefined ? { details } : {}),
      createdAt: this.nowIso(),
    });
  }

  onEvent(listener: (event: AgentEvent) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  async listAgents(): Promise<Agent[]> {
    return this.repo.list();
  }

  async getAgent(id: string): Promise<Agent | undefined> {
    return this.repo.get(id);
  }

  async listHistory(agentId: string): Promise<AgentHistoryEntry[]> {
    return this.repo.listHistory(agentId);
  }

  async listInstructionVersions(
    agentId: string
  ): Promise<AgentInstructionVersion[]> {
    return this.repo.listInstructionVersions(agentId);
  }

  async getDirectSubordinates(id: string): Promise<Agent[]> {
    const all = await this.repo.list();
    return all.filter((a) => a.reportsTo === id);
  }

  async isDelegationAllowed(
    superiorId: string,
    assigneeId: string
  ): Promise<boolean> {
    if (superiorId === "owner") return true;
    const assignee = await this.repo.get(assigneeId);
    if (!assignee) return false;
    return assignee.reportsTo === superiorId;
  }

  /** Verifica se definir reportsTo = parentId cria ciclo ou níveis inválidos. */
  private async validateHierarchy(
    agentId: string,
    parentId: string | null
  ): Promise<Error | null> {
    if (!parentId) return null;
    if (parentId === agentId) return new Error("Agente não pode ser superior de si mesmo");
    const parent = await this.repo.get(parentId);
    if (!parent) return new Error(`Agente superior não encontrado: ${parentId}`);

    // Verifica ciclo antes de qualquer restrição de nível
    let cursor: Agent | undefined = parent;
    const seen = new Set<string>();
    while (cursor) {
      if (seen.has(cursor.id) || cursor.id === agentId) {
        return new Error("Hierarquia inválida: ciclo detectado em reportsTo");
      }
      seen.add(cursor.id);
      cursor = cursor.reportsTo ? await this.repo.get(cursor.reportsTo) : undefined;
    }

    if (parent.level >= 3) {
      return new Error("Especialistas (nível 3) não podem ter subordinados");
    }
    return null;
  }

  async createAgent(input: CreateAgentInput): Promise<Result<Agent, Error>> {
    const name = input.name?.trim();
    const role = input.role?.trim();
    const department = input.department?.trim();
    if (!name || !role || !department) {
      return err(new Error("Nome, cargo (role) e departamento são obrigatórios"));
    }

    let id = input.id?.trim() || this.nextId();
    if (input.id && !ID_RE.test(id)) {
      return err(
        new Error("ID inválido: use letras minúsculas, números, hífen e underscore")
      );
    }
    if (await this.repo.get(id)) {
      return err(new Error(`Já existe agente com ID: ${id}`));
    }

    const reportsTo = input.reportsTo ?? null;
    const hierarchyError = await this.validateHierarchy(id, reportsTo);
    if (hierarchyError) return err(hierarchyError);

    const parent = reportsTo ? await this.repo.get(reportsTo) : undefined;
    const level = (input.level ??
      (parent ? Math.min(parent.level + 1, 3) : 1)) as AgentLevel;
    if (level < 1 || level > 3) {
      return err(new Error("Nível do agente deve estar entre 1 e 3 (proprietário é nível 0)"));
    }
    if (parent && level !== parent.level + 1 && level <= parent.level) {
      return err(new Error("Nível do agente deve ser maior que o do superior"));
    }

    const now = this.nowIso();
    const instructions = input.instructions ?? "";
    const status = input.status ?? "IDLE";
    const agent: Agent = {
      id,
      name,
      role,
      title: input.title?.trim() || role,
      department,
      description: input.description ?? "",
      objective: input.objective ?? "",
      responsibilities: input.responsibilities ?? [],
      instructions,
      instructionsVersion: 1,
      level,
      reportsTo,
      allowedTools: input.allowedTools ?? [],
      memoryScopes: input.memoryScopes ?? ["individual", "department"],
      model: {
        model: input.model?.model ?? DEFAULT_AGENT_MODEL,
        effort: input.model?.effort ?? "low",
        ...(input.model?.provider ? { provider: input.model.provider } : {}),
      },
      limits: { ...DEFAULT_LIMITS, ...input.limits },
      status,
      sessionId: null,
      createdAt: now,
      updatedAt: now,
    };

    const created = await this.repo.create(agent);
    await this.repo.addInstructionVersion({
      agentId: id,
      version: 1,
      instructions,
      createdBy: input.createdBy ?? "owner",
      createdAt: now,
    });
    await this.record(id, "created", input.createdBy ?? "owner", {
      role,
      department,
      reportsTo,
      status,
    });
    this.emit({ type: "created", agentId: id, details: created });
    return ok(created);
  }

  async updateAgent(
    id: string,
    patch: UpdateAgentInput,
    actor = "owner"
  ): Promise<Result<Agent, Error>> {
    const current = await this.repo.get(id);
    if (!current) return err(new Error(`Agente não encontrado: ${id}`));

    if (patch.name !== undefined && !patch.name.trim()) {
      return err(new Error("Nome não pode ser vazio"));
    }
    if (patch.role !== undefined && !patch.role.trim()) {
      return err(new Error("Cargo (role) não pode ser vazio"));
    }
    if (patch.department !== undefined && !patch.department.trim()) {
      return err(new Error("Departamento não pode ser vazio"));
    }

    let nextLevel = current.level;
    if (patch.reportsTo !== undefined && patch.reportsTo !== current.reportsTo) {
      const hierarchyError = await this.validateHierarchy(id, patch.reportsTo);
      if (hierarchyError) return err(hierarchyError);
      const parent = patch.reportsTo
        ? await this.repo.get(patch.reportsTo)
        : undefined;
      nextLevel = (parent ? parent.level + 1 : 1) as AgentLevel;
      if (nextLevel > 3) {
        return err(new Error("Profundidade máxima da hierarquia é nível 3"));
      }
    }

    const { instructions: _ignored, ...safePatch } = patch as UpdateAgentInput & {
      instructions?: string;
    };
    const updated = await this.repo.update(id, {
      ...safePatch,
      ...(safePatch.name !== undefined ? { name: safePatch.name.trim() } : {}),
      ...(safePatch.role !== undefined ? { role: safePatch.role.trim() } : {}),
      ...(safePatch.department !== undefined
        ? { department: safePatch.department.trim() }
        : {}),
      level: nextLevel,
      updatedAt: this.nowIso(),
    });
    if (!updated) return err(new Error(`Agente não encontrado: ${id}`));

    await this.record(id, "updated", actor, { ...patch });
    this.emit({ type: "updated", agentId: id, details: updated });
    return ok(updated);
  }

  async updateInstructions(
    id: string,
    instructions: string,
    actor = "owner"
  ): Promise<Result<Agent, Error>> {
    const current = await this.repo.get(id);
    if (!current) return err(new Error(`Agente não encontrado: ${id}`));
    if (typeof instructions !== "string" || !instructions.trim()) {
      return err(new Error("Instruções não podem ser vazias"));
    }

    const nextVersion = current.instructionsVersion + 1;
    const updatedAt = this.nowIso();
    const updated = await this.repo.update(id, {
      instructions,
      instructionsVersion: nextVersion,
      updatedAt,
    });
    if (!updated) return err(new Error(`Agente não encontrado: ${id}`));

    await this.repo.addInstructionVersion({
      agentId: id,
      version: nextVersion,
      instructions,
      createdBy: actor,
      createdAt: updatedAt,
    });
    await this.record(id, "instructions_updated", actor, {
      version: nextVersion,
      previousVersion: current.instructionsVersion,
    });
    this.emit({ type: "instructions_updated", agentId: id, details: updated });
    return ok(updated);
  }

  async setStatus(
    id: string,
    status: AgentStatus,
    actor = "system",
    action = "status_changed"
  ): Promise<Result<Agent, Error>> {
    const current = await this.repo.get(id);
    if (!current) return err(new Error(`Agente não encontrado: ${id}`));
    if (current.status === status) return ok(current);

    const updated = await this.repo.update(id, {
      status,
      updatedAt: this.nowIso(),
    });
    if (!updated) return err(new Error(`Agente não encontrado: ${id}`));
    await this.record(id, action, actor, { from: current.status, to: status });
    this.emit({ type: "status_changed", agentId: id, details: updated });
    return ok(updated);
  }

  async pauseAgent(id: string, actor = "owner"): Promise<Result<Agent, Error>> {
    return this.setStatus(id, "PAUSED", actor, "paused");
  }

  async activateAgent(id: string, actor = "owner"): Promise<Result<Agent, Error>> {
    return this.setStatus(id, "IDLE", actor, "activated");
  }

  async disableAgent(id: string, actor = "owner"): Promise<Result<Agent, Error>> {
    return this.setStatus(id, "DISABLED", actor, "disabled");
  }

  async startAgent(id: string, actor = "system"): Promise<Result<Agent, Error>> {
    const agent = await this.repo.get(id);
    if (!agent) return err(new Error(`Agente não encontrado: ${id}`));
    if (agent.status === "DISABLED") {
      return err(new Error(`Agente desativado: ${id}`));
    }
    if (agent.status === "PAUSED") {
      return err(new Error(`Agente pausado: ${id}`));
    }
    if (agent.status === "WORKING") return ok(agent);

    const updated = await this.repo.update(id, {
      status: "WORKING",
      updatedAt: this.nowIso(),
    });
    if (!updated) return err(new Error(`Agente não encontrado: ${id}`));
    await this.record(id, "started", actor);
    this.emit({ type: "started", agentId: id, details: updated });
    return ok(updated);
  }

  async stopAgent(id: string, actor = "owner"): Promise<Result<Agent, Error>> {
    const agent = await this.repo.get(id);
    if (!agent) return err(new Error(`Agente não encontrado: ${id}`));
    if (agent.status === "PAUSED") return ok(agent);

    const updated = await this.repo.update(id, {
      status: "PAUSED",
      updatedAt: this.nowIso(),
    });
    if (!updated) return err(new Error(`Agente não encontrado: ${id}`));
    await this.record(id, "stopped", actor);
    this.emit({ type: "stopped", agentId: id, details: updated });
    return ok(updated);
  }

  async deleteAgent(id: string, actor = "owner"): Promise<Result<Agent, Error>> {
    const current = await this.repo.get(id);
    if (!current) return err(new Error(`Agente não encontrado: ${id}`));
    const children = await this.getDirectSubordinates(id);
    if (children.length > 0) {
      return err(
        new Error(
          `Agente possui subordinados (${children.map((c) => c.id).join(", ")}); reatribua antes de excluir`
        )
      );
    }
    const removed = await this.repo.delete(id);
    if (!removed) return err(new Error(`Agente não encontrado: ${id}`));
    await this.record(id, "deleted", actor);
    this.emit({ type: "deleted", agentId: id, details: removed });
    return ok(removed);
  }

  /**
   * Executa uma tarefa no agente via AgentExecutionAdapter.
   */
  async executeAgentTask(
    agentId: string,
    task: AgentExecutionTask,
    options: {
      context?: string;
      restrictions?: string[];
      executionId?: string;
      timeoutMs?: number;
      maxTurns?: number;
      model?: { provider?: string; model?: string };
    } = {}
  ): Promise<Result<AgentExecutionResult, Error>> {
    const agent = await this.repo.get(agentId);
    if (!agent) return err(new Error(`Agente não encontrado: ${agentId}`));
    if (!this.options.adapter) {
      return err(new Error("Adaptador de execução não configurado"));
    }
    if (agent.status === "DISABLED" || agent.status === "PAUSED") {
      return err(
        new Error(`Agente ${agent.status.toLowerCase()}: ${agent.id}`)
      );
    }

    const executionId =
      options.executionId ??
      `exec_${randomUUID().replace(/-/g, "").slice(0, 12)}`;

    await this.setStatus(agentId, "WORKING", "system", "working");

    const working = (await this.repo.get(agentId)) ?? agent;
    const effectiveModel = options.model?.model
      ? {
          ...working.model,
          model: options.model.model,
          ...(options.model.provider ? { provider: options.model.provider } : {}),
        }
      : working.model;
    const request: AgentExecutionRequest = {
      executionId,
      agent: { ...working, model: effectiveModel },
      task,
      ...(options.context ? { context: options.context } : {}),
      ...(options.restrictions ? { restrictions: options.restrictions } : {}),
      timeoutMs: options.timeoutMs ?? working.limits.timeoutMs,
      maxTurns: options.maxTurns ?? working.limits.maxTurns,
    };

    this.emit({ type: "prompted", agentId, details: { taskId: task.id, executionId } });

    let result: Result<AgentExecutionResult, Error>;
    try {
      result = await this.options.adapter.execute(request);
    } catch (caught) {
      result = err(
        new Error(caught instanceof Error ? caught.message : String(caught))
      );
    }

    if (!result.ok) {
      await this.setStatus(agentId, "ERROR", "system", "execution_failed");
      await this.record(agentId, "execution_failed", "system", {
        taskId: task.id,
        executionId,
        error: result.error.message,
      });
      this.emit({ type: "error", agentId, details: result.error.message });
      return result;
    }

    const finishPatch: { status: AgentStatus; sessionId?: string } = {
      status: "IDLE",
    };
    if (result.value.sessionId && result.value.sessionId !== working.sessionId) {
      finishPatch.sessionId = result.value.sessionId;
    }
    await this.repo.update(agentId, {
      ...finishPatch,
      updatedAt: this.nowIso(),
    });
    await this.record(agentId, "execution_completed", "system", {
      taskId: task.id,
      executionId,
      adapter: result.value.adapter,
      durationMs: result.value.durationMs,
      sessionId: result.value.sessionId,
    });
    this.emit({ type: "updated", agentId, details: result.value });
    return result;
  }

  /** Compatibilidade com Ordem 002: recebe prompt textual simples. */
  async executePrompt(
    agentId: string,
    prompt: string,
    _model?: unknown
  ): Promise<Result<AgentExecutionResult, Error>> {
    if (!prompt?.trim()) return err(new Error("Prompt é obrigatório"));
    return this.executeAgentTask(agentId, {
      id: `prompt_${Date.now()}`,
      title: prompt.trim(),
    });
  }

  cancelExecution(executionId: string): boolean {
    return this.options.adapter?.cancel?.(executionId) ?? false;
  }

  /**
   * Seed idempotente da hierarquia padrão (Chief, gerentes, especialistas).
   */
  async seedDefaultAgents(): Promise<Agent[]> {
    const created: Agent[] = [];
    for (const definition of DEFAULT_AGENTS) {
      const id = definition.id as string;
      const existing = await this.repo.get(id);
      if (existing) continue;
      const result = await this.createAgent(definition);
      if (result.ok) created.push(result.value);
    }
    return created;
  }

  async close(): Promise<void> {
    await this.options.adapter?.close?.();
  }
}
