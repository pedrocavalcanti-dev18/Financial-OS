/**
 * @ai-company-os/memory-engine/engine
 * Memória vetorial com PostgreSQL + pgvector, escopos e metadados.
 */

import { Pool, type PoolConfig, type QueryResult } from "pg";
import type {
  MemoryAccessOptions,
  MemoryEntry,
  MemorySearchInput,
  MemorySearchResult,
  MemoryScope,
  MemoryStore,
  StoreMemoryInput,
} from "./types.js";

/** Dimensão dos embeddings armazenados (ex.: text-embedding-3-small). */
export const EMBEDDING_DIM = 1536;

function nextId(): string {
  return `mem_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
}

function toIso(value: unknown): string {
  if (value instanceof Date) return value.toISOString();
  return new Date(String(value)).toISOString();
}

function mapEntry(row: Record<string, unknown>): MemoryEntry {
  return {
    id: String(row.id),
    agentId: String(row.agent_id),
    content: String(row.content),
    scope: (row.scope as MemoryScope) ?? "individual",
    ...(row.department ? { department: String(row.department) } : {}),
    ...(row.project_id ? { projectId: String(row.project_id) } : {}),
    ...(row.source ? { source: String(row.source) } : {}),
    ...(row.confidence !== null && row.confidence !== undefined
      ? { confidence: Number(row.confidence) }
      : {}),
    ...(row.context && typeof row.context === "object"
      ? { context: row.context as Record<string, unknown> }
      : {}),
    createdAt: toIso(row.created_at),
  };
}

/**
 * Monta cláusula SQL de acesso por escopo, parametrizando valores.
 * `params` é mutado com os parâmetros adicionados.
 */
function buildAccessWhere(
  agentId: string,
  access: MemoryAccessOptions | undefined,
  params: unknown[]
): string {
  const scopes = access?.scopes ?? ["individual"];
  const effectiveAgentId = access?.agentId ?? agentId;
  const clauses: string[] = [];

  for (const scope of scopes) {
    if (scope === "individual") {
      params.push(effectiveAgentId);
      clauses.push(`(scope = 'individual' AND agent_id = $${params.length})`);
    } else if (scope === "department" && access?.department) {
      params.push(access.department);
      clauses.push(`(scope = 'department' AND department = $${params.length})`);
    } else if (scope === "project" && access?.projectId) {
      params.push(access.projectId);
      clauses.push(`(scope = 'project' AND project_id = $${params.length})`);
    } else if (scope === "shared") {
      clauses.push(`scope = 'shared'`);
    }
  }
  return clauses.length > 0 ? `(${clauses.join(" OR ")})` : "(FALSE)";
}

export class MemoryEngine implements MemoryStore {
  private pool: Pool;
  private ownsPool: boolean;

  constructor(connection: string | Pool | PoolConfig) {
    if (typeof connection === "string") {
      this.pool = new Pool({ connectionString: connection, max: 10 });
      this.ownsPool = true;
    } else if (connection instanceof Pool) {
      this.pool = connection;
      this.ownsPool = false;
    } else {
      this.pool = new Pool(connection);
      this.ownsPool = true;
    }
  }

  async storeMemory(input: StoreMemoryInput): Promise<MemoryEntry> {
    const id = nextId();
    const embeddingLiteral = `[${input.embedding.join(",")}]`;
    const result: QueryResult = await this.pool.query(
      `INSERT INTO agent_memories
         (id, agent_id, content, embedding, scope, department, project_id, source, confidence, context)
       VALUES ($1, $2, $3, $4::vector, $5, $6, $7, $8, $9, $10)
       RETURNING id, agent_id, content, scope, department, project_id, source, confidence, context, created_at`,
      [
        id,
        input.agentId,
        input.content,
        embeddingLiteral,
        input.scope ?? "individual",
        input.department ?? null,
        input.projectId ?? null,
        input.source ?? null,
        input.confidence ?? null,
        input.context ?? null,
      ]
    );
    return mapEntry(result.rows[0]);
  }

  async getMemory(id: string): Promise<MemoryEntry | undefined> {
    const result: QueryResult = await this.pool.query(
      `SELECT id, agent_id, content, scope, department, project_id, source,
              confidence, context, created_at
       FROM agent_memories
       WHERE id = $1`,
      [id]
    );
    return result.rows[0] ? mapEntry(result.rows[0]) : undefined;
  }

  async searchByEmbedding(
    agentId: string,
    queryEmbedding: number[],
    limit = 5,
    access?: MemoryAccessOptions
  ): Promise<MemorySearchResult[]> {
    const embeddingLiteral = `[${queryEmbedding.join(",")}]`;
    const params: unknown[] = [embeddingLiteral, limit];
    const where = buildAccessWhere(agentId, access, params);
    const result: QueryResult = await this.pool.query(
      `SELECT id, agent_id, content, scope, created_at,
              1 - (embedding <=> $1::vector)::float AS similarity
       FROM agent_memories
       WHERE ${where}
       ORDER BY embedding <=> $1::vector
       LIMIT $2`,
      params
    );

    return result.rows.map((row) => ({
      id: String(row.id),
      agentId: String(row.agent_id),
      content: String(row.content),
      scope: row.scope as MemoryScope,
      similarity: Number(row.similarity),
      createdAt: toIso(row.created_at),
    }));
  }

  async search(input: MemorySearchInput): Promise<MemorySearchResult[]> {
    if (!input.queryEmbedding || input.queryEmbedding.length === 0) {
      throw new Error(
        "Busca semântica em PostgreSQL requer queryEmbedding (configure um provedor de embeddings)"
      );
    }
    return this.searchByEmbedding(
      input.agentId,
      input.queryEmbedding,
      input.limit ?? 5,
      {
        scopes: input.scopes,
        department: input.department,
        projectId: input.projectId,
        agentId: input.agentId,
      }
    );
  }

  async listMemories(
    agentId: string,
    limit = 20,
    access?: MemoryAccessOptions
  ): Promise<MemoryEntry[]> {
    const params: unknown[] = [limit];
    const where = buildAccessWhere(agentId, access, params);
    const result: QueryResult = await this.pool.query(
      `SELECT id, agent_id, content, scope, department, project_id, source,
              confidence, context, created_at
       FROM agent_memories
       WHERE ${where}
       ORDER BY created_at DESC
       LIMIT $1`,
      params
    );
    return result.rows.map(mapEntry);
  }

  async deleteMemory(id: string): Promise<boolean> {
    const result: QueryResult = await this.pool.query(
      `DELETE FROM agent_memories WHERE id = $1`,
      [id]
    );
    return (result.rowCount ?? 0) > 0;
  }

  async ensureSchema(): Promise<void> {
    await this.pool.query(`
      CREATE TABLE IF NOT EXISTS agent_memories (
        id TEXT PRIMARY KEY,
        agent_id TEXT NOT NULL,
        content TEXT NOT NULL,
        embedding vector(${EMBEDDING_DIM}),
        scope TEXT NOT NULL DEFAULT 'individual'
          CHECK (scope IN ('individual', 'department', 'project', 'shared')),
        department TEXT,
        project_id TEXT,
        source TEXT,
        confidence REAL,
        context JSONB,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
      );
      CREATE INDEX IF NOT EXISTS idx_agent_memories_agent_id
        ON agent_memories(agent_id);
      CREATE INDEX IF NOT EXISTS idx_agent_memories_scope
        ON agent_memories(scope);
      CREATE INDEX IF NOT EXISTS idx_agent_memories_embedding
        ON agent_memories USING ivfflat (embedding vector_cosine_ops)
        WITH (lists = 100);
    `);
  }

  async close(): Promise<void> {
    if (this.ownsPool) {
      await this.pool.end();
    }
  }
}
