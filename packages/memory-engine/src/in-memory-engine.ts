/**
 * @ai-company-os/memory-engine/in-memory-engine
 * Implementação em memória com escopos e metadados (testes/dev).
 */

import { randomUUID } from "node:crypto";
import type {
  MemoryAccessOptions,
  MemoryEntry,
  MemoryScope,
  MemorySearchInput,
  MemorySearchResult,
  MemoryStore,
  StoreMemoryInput,
} from "./types.js";

function cosineSimilarity(a: number[], b: number[]): number {
  const len = Math.min(a.length, b.length);
  let dot = 0;
  let normA = 0;
  let normB = 0;
  for (let i = 0; i < len; i += 1) {
    dot += a[i] * b[i];
    normA += a[i] * a[i];
    normB += b[i] * b[i];
  }
  if (normA === 0 || normB === 0) return 0;
  return dot / (Math.sqrt(normA) * Math.sqrt(normB));
}

function keywordSimilarity(query: string, content: string): number {
  const terms = Array.from(
    new Set(
      query
        .toLowerCase()
        .split(/[^a-z0-9à-ú]+/i)
        .filter((t) => t.length > 1)
    )
  );
  if (terms.length === 0) return 0;
  const haystack = content.toLowerCase();
  const hits = terms.filter((t) => haystack.includes(t)).length;
  return hits / terms.length;
}

type StoredEntry = MemoryEntry & { embedding: number[] };

function matchesAccess(
  entry: StoredEntry,
  agentId: string,
  access?: MemoryAccessOptions
): boolean {
  const scopes = access?.scopes ?? ["individual"];
  const effectiveAgentId = access?.agentId ?? agentId;
  for (const scope of scopes) {
    if (
      scope === "individual" &&
      entry.scope === "individual" &&
      entry.agentId === effectiveAgentId
    ) {
      return true;
    }
    if (
      scope === "department" &&
      entry.scope === "department" &&
      access?.department &&
      entry.department === access.department
    ) {
      return true;
    }
    if (
      scope === "project" &&
      entry.scope === "project" &&
      access?.projectId &&
      entry.projectId === access.projectId
    ) {
      return true;
    }
    if (scope === "shared" && entry.scope === "shared") {
      return true;
    }
  }
  return false;
}

export class InMemoryMemoryEngine implements MemoryStore {
  private entries = new Map<string, StoredEntry>();

  async storeMemory(input: StoreMemoryInput): Promise<MemoryEntry> {
    const scope: MemoryScope = input.scope ?? "individual";
    const entry: StoredEntry = {
      id: `mem_${randomUUID().replace(/-/g, "").slice(0, 12)}`,
      agentId: input.agentId,
      content: input.content,
      scope,
      ...(input.department ? { department: input.department } : {}),
      ...(input.projectId ? { projectId: input.projectId } : {}),
      ...(input.source ? { source: input.source } : {}),
      ...(input.confidence !== undefined ? { confidence: input.confidence } : {}),
      ...(input.context ? { context: input.context } : {}),
      embedding: [...input.embedding],
      createdAt: new Date().toISOString(),
    };
    this.entries.set(entry.id, entry);
    return this.toPublic(entry);
  }

  private toPublic(entry: StoredEntry): MemoryEntry {
    const { embedding: _embedding, ...publicEntry } = entry;
    return publicEntry;
  }

  async getMemory(id: string): Promise<MemoryEntry | undefined> {
    const entry = this.entries.get(id);
    return entry ? this.toPublic(entry) : undefined;
  }

  async searchByEmbedding(
    agentId: string,
    queryEmbedding: number[],
    limit = 5,
    access?: MemoryAccessOptions
  ): Promise<MemorySearchResult[]> {
    return Array.from(this.entries.values())
      .filter((entry) => matchesAccess(entry, agentId, access))
      .map((entry) => ({
        id: entry.id,
        agentId: entry.agentId,
        content: entry.content,
        scope: entry.scope,
        similarity: cosineSimilarity(queryEmbedding, entry.embedding),
        createdAt: entry.createdAt,
      }))
      .sort((a, b) => b.similarity - a.similarity)
      .slice(0, limit);
  }

  async search(input: MemorySearchInput): Promise<MemorySearchResult[]> {
    if (input.queryEmbedding && input.queryEmbedding.length > 0) {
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
    const limit = input.limit ?? 5;
    const access: MemoryAccessOptions = {
      scopes: input.scopes,
      department: input.department,
      projectId: input.projectId,
      agentId: input.agentId,
    };
    return Array.from(this.entries.values())
      .filter((entry) => matchesAccess(entry, input.agentId, access))
      .map((entry) => ({
        id: entry.id,
        agentId: entry.agentId,
        content: entry.content,
        scope: entry.scope,
        similarity: keywordSimilarity(input.query, entry.content),
        createdAt: entry.createdAt,
      }))
      .sort(
        (a, b) =>
          b.similarity - a.similarity ||
          b.createdAt.localeCompare(a.createdAt)
      )
      .slice(0, limit);
  }

  async listMemories(
    agentId: string,
    limit = 20,
    access?: MemoryAccessOptions
  ): Promise<MemoryEntry[]> {
    return Array.from(this.entries.values())
      .filter((entry) => matchesAccess(entry, agentId, access))
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
      .slice(0, limit)
      .map((entry) => this.toPublic(entry));
  }

  async deleteMemory(id: string): Promise<boolean> {
    return this.entries.delete(id);
  }

  async ensureSchema(): Promise<void> {
    // Nada a inicializar em memória.
  }

  async close(): Promise<void> {
    this.entries.clear();
  }
}
