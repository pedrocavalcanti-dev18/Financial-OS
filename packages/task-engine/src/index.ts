/**
 * @ai-company-os/task-engine
 * Motor de tarefas, delegação, histórico, comunicação e recuperação.
 */

export type {
  Task,
  TaskStatus,
  TaskPriority,
  TaskEvidence,
  CreateTaskInput,
  TaskExecution,
  TaskHistoryEntry,
  TaskMessage,
  TaskMessageType,
  TaskRepository,
  AgentPorts,
  MemoryPort,
  ModelRouterPort,
} from "./types.js";

export { TASK_MESSAGE_TYPES } from "./types.js";
export { InMemoryTaskRepository } from "./in-memory-repository.js";
export {
  TaskEngine,
  mapWithConcurrency,
  type TaskEngineDeps,
  type TaskEngineLimits,
} from "./engine.js";
