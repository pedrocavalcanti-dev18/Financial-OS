/**
 * Container de injeção de dependências da API (Ordem 003).
 * Puro: recebe pool/config e monta registry, task engine, memória, approvals,
 * auth, orquestrador e adaptador de execução.
 */

import type { Pool } from "pg";
import {
  AgentRegistryService,
  AgentRuntimeService,
  AgentService,
  CommandCodeAdapter,
  InMemoryAgentRepository,
  OpenCodeExecutor,
  type AgentExecutionAdapter,
} from "@ai-company-os/agent-core";
import {
  InMemoryModelRouteRepository,
  ModelRouterService,
} from "@ai-company-os/model-router";
import {
  InMemoryMemoryEngine,
  MemoryEngine,
  type EmbeddingProvider,
  type MemoryStore,
} from "@ai-company-os/memory-engine";
import {
  InMemoryTaskRepository,
  TaskEngine,
  type TaskEngineLimits,
} from "@ai-company-os/task-engine";
import type { UserRepository } from "../auth/types.js";
import type { AuditRepository } from "../audit/types.js";
import type { ApprovalRepository } from "../approvals/types.js";
import {
  InMemoryApprovalRepository,
  InMemoryAuditRepository,
  InMemoryUserRepository,
} from "../repositories/in-memory.js";
import { PostgresAgentRepository } from "../repositories/agent-repository.js";
import { PostgresModelRouteRepository } from "../repositories/model-route-repository.js";
import { PostgresTaskRepository } from "../repositories/task-repository.js";
import { PostgresApprovalRepository } from "../repositories/approval-repository.js";
import {
  PostgresAuditRepository,
  PostgresUserRepository,
} from "../repositories/user-audit-repositories.js";
import { AuthService } from "./auth.js";
import { OrchestratorService } from "./orchestrator.js";

export type PersistenceMode = "memory" | "postgres";

export interface ContainerConfig {
  persistence: PersistenceMode;
  pool?: Pool;
  jwtSecret: string;
  jwtExpiresIn: string;
  opencodeTimeoutMs: number;
  executionAdapter?: "command-code" | "opencode";
  commandCode?: {
    model?: string;
    effort?: string;
    maxTurns?: number;
    timeoutMs?: number;
    cwd?: string;
  };
  /** Injeção para testes (fake adapter). */
  adapter?: AgentExecutionAdapter;
  /** Provedor de embeddings opcional (ex.: openai-compatible); desativado por padrão. */
  embeddingProvider?: EmbeddingProvider;
  taskLimits?: Partial<TaskEngineLimits>;
  maxConcurrent?: number;
}

export interface AppContainer {
  persistence: PersistenceMode;
  adapter: AgentExecutionAdapter;
  embeddingProvider?: EmbeddingProvider;
  /** Facade combinada mantida por compatibilidade. */
  agentService: AgentService;
  /** Cadastro/definições/hierarquia/instruções (sem execução). */
  agentRegistry: AgentRegistryService;
  /** Execução/runtime/sessão (sem CRUD de cadastro). */
  agentRuntime: AgentRuntimeService;
  modelRouter: ModelRouterService;
  taskEngine: TaskEngine;
  memoryEngine: MemoryStore;
  users: UserRepository;
  audit: AuditRepository;
  approvals: ApprovalRepository;
  auth: AuthService;
  orchestrator: OrchestratorService;
  close(): Promise<void>;
}

export function createContainer(config: ContainerConfig): AppContainer {
  const isPostgres = config.persistence === "postgres";
  if (isPostgres && !config.pool) {
    throw new Error("PERSISTENCE=postgres requer um pool PostgreSQL");
  }
  const pool = config.pool as Pool;

  const agentRepo = isPostgres
    ? new PostgresAgentRepository(pool)
    : new InMemoryAgentRepository();
  const modelRouteRepo = isPostgres
    ? new PostgresModelRouteRepository(pool)
    : new InMemoryModelRouteRepository();
  const taskRepo = isPostgres
    ? new PostgresTaskRepository(pool)
    : new InMemoryTaskRepository();
  const memoryEngine: MemoryStore = isPostgres
    ? new MemoryEngine(pool)
    : new InMemoryMemoryEngine();
  const users: UserRepository = isPostgres
    ? new PostgresUserRepository(pool)
    : new InMemoryUserRepository();
  const audit: AuditRepository = isPostgres
    ? new PostgresAuditRepository(pool)
    : new InMemoryAuditRepository();
  const approvals: ApprovalRepository = isPostgres
    ? new PostgresApprovalRepository(pool)
    : new InMemoryApprovalRepository();

  const adapter: AgentExecutionAdapter =
    config.adapter ??
    (config.executionAdapter === "opencode"
      ? new OpenCodeExecutor({ timeoutMs: config.opencodeTimeoutMs })
      : new CommandCodeAdapter({
          model: config.commandCode?.model,
          effort: config.commandCode?.effort,
          maxTurns: config.commandCode?.maxTurns,
          timeoutMs: config.commandCode?.timeoutMs ?? 180_000,
          cwd: config.commandCode?.cwd,
        }));

  const agentService = new AgentService(agentRepo, { adapter });
  const agentRegistry = new AgentRegistryService(agentService);
  const agentRuntime = new AgentRuntimeService(agentService);
  const modelRouter = new ModelRouterService(modelRouteRepo);

  const taskEngine = new TaskEngine({
    tasks: taskRepo,
    agents: {
      getAgent: (id) => agentRegistry.getAgent(id),
      startAgent: (id) => agentRuntime.startAgent(id),
      stopAgent: (id) => agentRuntime.stopAgent(id),
      executeTask: (agentId, task, options) =>
        agentRuntime.executeAgentTask(agentId, task, options),
      cancelExecution: (executionId) => agentRuntime.cancelExecution(executionId),
      setStatus: (id, status, actor) =>
        agentRuntime.setStatus(id, status, actor),
    },
    memory: memoryEngine,
    modelRouter: {
      resolveRouteForAgent: (agent) => modelRouter.resolveRouteForAgent(agent),
    },
    limits: config.taskLimits,
  });

  const auth = new AuthService(users, config.jwtSecret, config.jwtExpiresIn);
  const orchestrator = new OrchestratorService({
    agents: agentRegistry,
    tasks: taskEngine,
    maxConcurrent: config.maxConcurrent ?? 2,
  });

  const close = async (): Promise<void> => {
    await agentService.close();
    await memoryEngine.close?.();
    await taskEngine.close();
  };

  return {
    persistence: config.persistence,
    adapter,
    ...(config.embeddingProvider
      ? { embeddingProvider: config.embeddingProvider }
      : {}),
    agentService,
    agentRegistry,
    agentRuntime,
    modelRouter,
    taskEngine,
    memoryEngine,
    users,
    audit,
    approvals,
    auth,
    orchestrator,
    close,
  };
}
