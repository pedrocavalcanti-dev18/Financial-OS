/**
 * @ai-company-os/memory-engine/types
 * Tipos e porta da camada de memória vetorial com escopos.
 */

export type MemoryScope = "individual" | "department" | "project" | "shared";

export const MEMORY_SCOPE_VALUES: readonly MemoryScope[] = [
  "individual",
  "department",
  "project",
  "shared",
] as const;

export interface MemoryEntry {
  id: string;
  agentId: string;
  content: string;
  scope: MemoryScope;
  department?: string;
  projectId?: string;
  source?: string;
  confidence?: number;
  context?: Record<string, unknown>;
  embedding?: number[];
  createdAt: string;
}

export interface MemorySearchInput {
  agentId: string;
  query: string;
  limit?: number;
  scopes?: MemoryScope[];
  department?: string;
  projectId?: string;
  /** Vetor da consulta; obrigatório para busca semântica em PostgreSQL. */
  queryEmbedding?: number[];
}

export interface MemoryAccessOptions {
  scopes?: MemoryScope[];
  agentId?: string;
  department?: string;
  projectId?: string;
}

export interface MemorySearchResult {
  id: string;
  agentId: string;
  content: string;
  scope?: MemoryScope;
  similarity: number;
  createdAt: string;
}

export interface StoreMemoryInput {
  agentId: string;
  content: string;
  embedding: number[];
  scope?: MemoryScope;
  department?: string;
  projectId?: string;
  source?: string;
  confidence?: number;
  context?: Record<string, unknown>;
}

/** Porta comum entre o MemoryEngine (pgvector) e o InMemoryMemoryEngine. */
export interface MemoryStore {
  storeMemory(input: StoreMemoryInput): Promise<MemoryEntry>;
  getMemory(id: string): Promise<MemoryEntry | undefined>;
  searchByEmbedding(
    agentId: string,
    queryEmbedding: number[],
    limit?: number,
    access?: MemoryAccessOptions
  ): Promise<MemorySearchResult[]>;
  search(input: MemorySearchInput): Promise<MemorySearchResult[]>;
  listMemories(
    agentId: string,
    limit?: number,
    access?: MemoryAccessOptions
  ): Promise<MemoryEntry[]>;
  deleteMemory(id: string): Promise<boolean>;
  ensureSchema?(): Promise<void>;
  close?(): Promise<void>;
}
