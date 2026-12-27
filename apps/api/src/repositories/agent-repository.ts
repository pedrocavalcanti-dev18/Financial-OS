/**
 * Implementação PostgreSQL de AgentRepository (Ordem 003):
 * registro completo, histórico e versões de instruções.
 */

import type { Pool } from "pg";
import type {
  Agent,
  AgentHistoryEntry,
  AgentInstructionVersion,
  AgentLevel,
  AgentModelConfig,
  AgentRepository,
  AgentRepositoryPatch,
  AgentStatus,
  MemoryScope,
} from "@ai-company-os/agent-core";

interface AgentRow {
  id: string;
  name: string;
  role: string;
  title: string;
  department: string;
  description: string;
  objective: string;
  responsibilities: string[] | string;
  instructions: string;
  instructions_version: number;
  level: number;
  reports_to: string | null;
  allowed_tools: string[] | string;
  memory_scopes: string[] | string;
  model_config: AgentModelConfig | string;
  limits: Record<string, unknown> | string;
  status: AgentStatus;
  session_id: string | null;
  created_at: Date | string;
  updated_at: Date | string;
}

interface HistoryRow {
  id: string;
  agent_id: string;
  action: string;
  actor: string;
  details: unknown;
  created_at: Date | string;
}

interface VersionRow {
  id: string;
  agent_id: string;
  version: number;
  instructions: string;
  created_by: string;
  created_at: Date | string;
}

function toIso(value: Date | string): string {
  return value instanceof Date
    ? value.toISOString()
    : new Date(value).toISOString();
}

function parseJson<T>(value: unknown, fallback: T): T {
  if (typeof value === "string") {
    try {
      return JSON.parse(value) as T;
    } catch {
      return fallback;
    }
  }
  return (value as T | undefined | null) ?? fallback;
}

function mapAgent(row: AgentRow): Agent {
  return {
    id: row.id,
    name: row.name,
    role: row.role,
    title: row.title || row.role,
    department: row.department,
    description: row.description,
    objective: row.objective,
    responsibilities: parseJson<string[]>(row.responsibilities, []),
    instructions: row.instructions,
    instructionsVersion: row.instructions_version,
    level: row.level as AgentLevel,
    reportsTo: row.reports_to,
    allowedTools: parseJson<string[]>(row.allowed_tools, []),
    memoryScopes: parseJson<MemoryScope[]>(row.memory_scopes, [
      "individual",
      "department",
    ]),
    model: parseJson<AgentModelConfig>(row.model_config, {
      model: "deepseek/deepseek-v4.1-flash",
      effort: "low",
    }),
    limits: parseJson<Record<string, unknown>>(row.limits, {}),
    status: row.status,
    sessionId: row.session_id,
    createdAt: toIso(row.created_at),
    updatedAt: toIso(row.updated_at),
  };
}

function mapHistory(row: HistoryRow): AgentHistoryEntry {
  return {
    id: row.id,
    agentId: row.agent_id,
    action: row.action,
    actor: row.actor,
    ...(row.details !== null && row.details !== undefined
      ? { details: row.details }
      : {}),
    createdAt: toIso(row.created_at),
  };
}

function mapVersion(row: VersionRow): AgentInstructionVersion {
  return {
    id: row.id,
    agentId: row.agent_id,
    version: row.version,
    instructions: row.instructions,
    createdBy: row.created_by,
    createdAt: toIso(row.created_at),
  };
}

function j(value: unknown): string {
  return JSON.stringify(value);
}

export class PostgresAgentRepository implements AgentRepository {
  constructor(private readonly pool: Pool) {}

  async list(): Promise<Agent[]> {
    const result = await this.pool.query<AgentRow>(
      `SELECT * FROM agents ORDER BY level ASC, created_at ASC`
    );
    return result.rows.map(mapAgent);
  }

  async get(id: string): Promise<Agent | undefined> {
    const result = await this.pool.query<AgentRow>(
      `SELECT * FROM agents WHERE id = $1`,
      [id]
    );
    return result.rows[0] ? mapAgent(result.rows[0]) : undefined;
  }

  async create(agent: Agent): Promise<Agent> {
    const result = await this.pool.query<AgentRow>(
      `INSERT INTO agents (
         id, name, role, title, department, description, objective,
         responsibilities, instructions, instructions_version, level,
         reports_to, allowed_tools, memory_scopes, model_config, limits,
         status, session_id, created_at, updated_at
       ) VALUES (
         $1, $2, $3, $4, $5, $6, $7,
         $8::jsonb, $9, $10, $11,
         $12, $13::jsonb, $14::jsonb, $15::jsonb, $16::jsonb,
         $17, $18, $19, $20
       ) RETURNING *`,
      [
        agent.id,
        agent.name,
        agent.role,
        agent.title,
        agent.department,
        agent.description,
        agent.objective,
        j(agent.responsibilities),
        agent.instructions,
        agent.instructionsVersion,
        agent.level,
        agent.reportsTo,
        j(agent.allowedTools),
        j(agent.memoryScopes),
        j(agent.model),
        j(agent.limits),
        agent.status,
        agent.sessionId,
        agent.createdAt,
        agent.updatedAt,
      ]
    );
    return mapAgent(result.rows[0]);
  }

  async update(
    id: string,
    patch: AgentRepositoryPatch
  ): Promise<Agent | undefined> {
    const fields: string[] = [];
    const values: unknown[] = [];
    let index = 1;

    const set = (column: string, value: unknown, cast?: string) => {
      fields.push(`${column} = $${index++}${cast ?? ""}`);
      values.push(value);
    };

    if (patch.name !== undefined) set("name", patch.name);
    if (patch.role !== undefined) set("role", patch.role);
    if (patch.title !== undefined) set("title", patch.title);
    if (patch.department !== undefined) set("department", patch.department);
    if (patch.description !== undefined) set("description", patch.description);
    if (patch.objective !== undefined) set("objective", patch.objective);
    if (patch.responsibilities !== undefined)
      set("responsibilities", j(patch.responsibilities), "::jsonb");
    if (patch.reportsTo !== undefined) set("reports_to", patch.reportsTo);
    if (patch.allowedTools !== undefined)
      set("allowed_tools", j(patch.allowedTools), "::jsonb");
    if (patch.memoryScopes !== undefined)
      set("memory_scopes", j(patch.memoryScopes), "::jsonb");
    if (patch.model !== undefined) {
      const merged = await this.get(id);
      set(
        "model_config",
        j({ ...(merged?.model ?? {}), ...patch.model }),
        "::jsonb"
      );
    }
    if (patch.limits !== undefined) {
      const merged = await this.get(id);
      set("limits", j({ ...(merged?.limits ?? {}), ...patch.limits }), "::jsonb");
    }
    if (patch.level !== undefined) set("level", patch.level);
    if (patch.status !== undefined) set("status", patch.status);
    if (patch.sessionId !== undefined) set("session_id", patch.sessionId);
    if (patch.instructions !== undefined) set("instructions", patch.instructions);
    if (patch.instructionsVersion !== undefined)
      set("instructions_version", patch.instructionsVersion);

    set("updated_at", patch.updatedAt);

    values.push(id);
    const result = await this.pool.query<AgentRow>(
      `UPDATE agents SET ${fields.join(", ")} WHERE id = $${index} RETURNING *`,
      values
    );
    return result.rows[0] ? mapAgent(result.rows[0]) : undefined;
  }

  async delete(id: string): Promise<Agent | undefined> {
    const result = await this.pool.query<AgentRow>(
      `DELETE FROM agents WHERE id = $1 RETURNING *`,
      [id]
    );
    return result.rows[0] ? mapAgent(result.rows[0]) : undefined;
  }

  async addHistory(
    entry: Omit<AgentHistoryEntry, "id" | "createdAt"> & { createdAt?: string }
  ): Promise<AgentHistoryEntry> {
    const id = `aghist_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const result = await this.pool.query<HistoryRow>(
      `INSERT INTO agent_history (id, agent_id, action, actor, details, created_at)
       VALUES ($1, $2, $3, $4, $5::jsonb, $6)
       RETURNING *`,
      [
        id,
        entry.agentId,
        entry.action,
        entry.actor,
        entry.details !== undefined ? j(entry.details) : null,
        entry.createdAt ?? new Date().toISOString(),
      ]
    );
    return mapHistory(result.rows[0]);
  }

  async listHistory(agentId: string): Promise<AgentHistoryEntry[]> {
    const result = await this.pool.query<HistoryRow>(
      `SELECT * FROM agent_history WHERE agent_id = $1 ORDER BY created_at DESC`,
      [agentId]
    );
    return result.rows.map(mapHistory);
  }

  async addInstructionVersion(
    entry: Omit<AgentInstructionVersion, "id" | "createdAt"> & {
      createdAt?: string;
    }
  ): Promise<AgentInstructionVersion> {
    const id = `aginst_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const result = await this.pool.query<VersionRow>(
      `INSERT INTO agent_instruction_versions
         (id, agent_id, version, instructions, created_by, created_at)
       VALUES ($1, $2, $3, $4, $5, $6)
       RETURNING *`,
      [
        id,
        entry.agentId,
        entry.version,
        entry.instructions,
        entry.createdBy,
        entry.createdAt ?? new Date().toISOString(),
      ]
    );
    return mapVersion(result.rows[0]);
  }

  async listInstructionVersions(
    agentId: string
  ): Promise<AgentInstructionVersion[]> {
    const result = await this.pool.query<VersionRow>(
      `SELECT * FROM agent_instruction_versions WHERE agent_id = $1 ORDER BY version DESC`,
      [agentId]
    );
    return result.rows.map(mapVersion);
  }
}
