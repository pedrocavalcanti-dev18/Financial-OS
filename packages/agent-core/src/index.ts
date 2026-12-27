/**
 * @ai-company-os/agent-core
 * Registro de agentes (hierarquia, instruções versionadas, histórico),
 * serviço de execução e adaptadores de motor (Command Code e OpenCode).
 */

export type {
  Agent,
  AgentStatus,
  AgentLevel,
  AgentModelConfig,
  AgentLimits,
  MemoryScope,
  CreateAgentInput,
  UpdateAgentInput,
  AgentRepository,
  AgentRepositoryPatch,
  AgentHistoryEntry,
  AgentInstructionVersion,
  AgentEvent,
  AgentExecutionTask,
  AgentExecutionRequest,
  AgentExecutionResult,
  AgentExecutionEvidence,
  AgentExecutionAdapter,
  AgentExecutor,
} from "./types.js";

export { AGENT_STATUSES, MEMORY_SCOPES } from "./types.js";
export { InMemoryAgentRepository } from "./in-memory-repository.js";
export { AgentService, type AgentServiceOptions } from "./service.js";
export {
  AgentRegistryService,
  AgentRuntimeService,
} from "./services.js";
export {
  OpenCodeExecutor,
  type OpenCodeExecutorOptions,
  type OpenCodeHostLike,
} from "./opencode-executor.js";
export {
  CommandCodeAdapter,
  resolveCommandCodeCli,
  DEFAULT_COMMAND_CODE_MODEL,
  type CommandCodeAdapterOptions,
} from "./command-code-adapter.js";
export { buildStructuredPrompt } from "./prompt.js";
export { DEFAULT_AGENTS, DEFAULT_AGENT_MODEL } from "./seed-agents.js";
