/**
 * Separação explícita entre CADASTRO (AgentRegistryService) e EXECUÇÃO
 * (AgentRuntimeService). Ambas compartilham o mesmo AgentRepository via
 * AgentService, mas expõem superfícies distintas:
 *  - Registry: identidade, hierarquia, instruções, histórico, status admin, seed.
 *  - Runtime: ciclo de execução (WORKING), execução via adapter, sessão, cancelamento.
 */

import type { Result } from "@ai-company-os/shared";
import type {
  Agent,
  AgentExecutionResult,
  AgentExecutionTask,
  AgentHistoryEntry,
  AgentInstructionVersion,
  AgentStatus,
  CreateAgentInput,
  UpdateAgentInput,
} from "./types.js";
import type { AgentService } from "./service.js";

export class AgentRegistryService {
  constructor(private readonly service: AgentService) {}

  listAgents(): Promise<Agent[]> {
    return this.service.listAgents();
  }
  getAgent(id: string): Promise<Agent | undefined> {
    return this.service.getAgent(id);
  }
  listHistory(agentId: string): Promise<AgentHistoryEntry[]> {
    return this.service.listHistory(agentId);
  }
  listInstructionVersions(agentId: string): Promise<AgentInstructionVersion[]> {
    return this.service.listInstructionVersions(agentId);
  }
  getDirectSubordinates(id: string): Promise<Agent[]> {
    return this.service.getDirectSubordinates(id);
  }
  isDelegationAllowed(superiorId: string, assigneeId: string): Promise<boolean> {
    return this.service.isDelegationAllowed(superiorId, assigneeId);
  }
  createAgent(input: CreateAgentInput): Promise<Result<Agent, Error>> {
    return this.service.createAgent(input);
  }
  updateAgent(
    id: string,
    patch: UpdateAgentInput,
    actor?: string
  ): Promise<Result<Agent, Error>> {
    return this.service.updateAgent(id, patch, actor);
  }
  updateInstructions(
    id: string,
    instructions: string,
    actor?: string
  ): Promise<Result<Agent, Error>> {
    return this.service.updateInstructions(id, instructions, actor);
  }
  pauseAgent(id: string, actor?: string): Promise<Result<Agent, Error>> {
    return this.service.pauseAgent(id, actor);
  }
  activateAgent(id: string, actor?: string): Promise<Result<Agent, Error>> {
    return this.service.activateAgent(id, actor);
  }
  disableAgent(id: string, actor?: string): Promise<Result<Agent, Error>> {
    return this.service.disableAgent(id, actor);
  }
  deleteAgent(id: string, actor?: string): Promise<Result<Agent, Error>> {
    return this.service.deleteAgent(id, actor);
  }
  seedDefaultAgents(): Promise<Agent[]> {
    return this.service.seedDefaultAgents();
  }
}

export class AgentRuntimeService {
  constructor(private readonly service: AgentService) {}

  startAgent(id: string, actor?: string): Promise<Result<Agent, Error>> {
    return this.service.startAgent(id, actor);
  }
  stopAgent(id: string, actor?: string): Promise<Result<Agent, Error>> {
    return this.service.stopAgent(id, actor);
  }
  setStatus(
    id: string,
    status: AgentStatus,
    actor?: string,
    action?: string
  ): Promise<Result<Agent, Error>> {
    return this.service.setStatus(id, status, actor, action);
  }
  executeAgentTask(
    agentId: string,
    task: AgentExecutionTask,
    options?: Parameters<AgentService["executeAgentTask"]>[2]
  ): Promise<Result<AgentExecutionResult, Error>> {
    return this.service.executeAgentTask(agentId, task, options);
  }
  executePrompt(
    agentId: string,
    prompt: string,
    model?: unknown
  ): Promise<Result<AgentExecutionResult, Error>> {
    return this.service.executePrompt(agentId, prompt, model);
  }
  cancelExecution(executionId: string): boolean {
    return this.service.cancelExecution(executionId);
  }
  close(): Promise<void> {
    return this.service.close();
  }
}
