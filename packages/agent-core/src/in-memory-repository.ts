/**
 * @ai-company-os/agent-core/in-memory-repository
 * Repositório em memória de agentes, histórico e versões de instruções.
 */

import { randomUUID } from "node:crypto";
import type {
  Agent,
  AgentHistoryEntry,
  AgentInstructionVersion,
  AgentRepository,
  AgentRepositoryPatch,
} from "./types.js";

export class InMemoryAgentRepository implements AgentRepository {
  private agents = new Map<string, Agent>();
  private history: AgentHistoryEntry[] = [];
  private instructionVersions: AgentInstructionVersion[] = [];

  async list(): Promise<Agent[]> {
    return Array.from(this.agents.values()).sort((a, b) => {
      if (a.level !== b.level) return a.level - b.level;
      return a.createdAt.localeCompare(b.createdAt);
    });
  }

  async get(id: string): Promise<Agent | undefined> {
    const agent = this.agents.get(id);
    return agent ? { ...agent } : undefined;
  }

  async create(agent: Agent): Promise<Agent> {
    this.agents.set(agent.id, { ...agent });
    return { ...agent };
  }

  async update(
    id: string,
    patch: AgentRepositoryPatch
  ): Promise<Agent | undefined> {
    const current = this.agents.get(id);
    if (!current) return undefined;
    const updated: Agent = {
      ...current,
      ...patch,
      id: current.id,
      createdAt: current.createdAt,
      model: patch.model ? { ...current.model, ...patch.model } : current.model,
      limits: patch.limits ? { ...current.limits, ...patch.limits } : current.limits,
      updatedAt: patch.updatedAt,
    };
    this.agents.set(id, updated);
    return { ...updated };
  }

  async delete(id: string): Promise<Agent | undefined> {
    const current = this.agents.get(id);
    if (!current) return undefined;
    this.agents.delete(id);
    return current;
  }

  async addHistory(
    entry: Omit<AgentHistoryEntry, "id" | "createdAt"> & { createdAt?: string }
  ): Promise<AgentHistoryEntry> {
    const full: AgentHistoryEntry = {
      ...entry,
      id: `aghist_${randomUUID().replace(/-/g, "").slice(0, 12)}`,
      createdAt: entry.createdAt ?? new Date().toISOString(),
    };
    this.history.push(full);
    return full;
  }

  async listHistory(agentId: string): Promise<AgentHistoryEntry[]> {
    return this.history
      .filter((h) => h.agentId === agentId)
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt));
  }

  async addInstructionVersion(
    entry: Omit<AgentInstructionVersion, "id" | "createdAt"> & {
      createdAt?: string;
    }
  ): Promise<AgentInstructionVersion> {
    const full: AgentInstructionVersion = {
      ...entry,
      id: `aginst_${randomUUID().replace(/-/g, "").slice(0, 12)}`,
      createdAt: entry.createdAt ?? new Date().toISOString(),
    };
    this.instructionVersions.push(full);
    return full;
  }

  async listInstructionVersions(
    agentId: string
  ): Promise<AgentInstructionVersion[]> {
    return this.instructionVersions
      .filter((v) => v.agentId === agentId)
      .sort((a, b) => b.version - a.version);
  }
}
