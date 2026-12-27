/**
 * @ai-company-os/memory-engine
 * Memória vetorial (pgvector) e em memória, com escopos e metadados.
 */

export type {
  MemoryEntry,
  MemorySearchInput,
  MemorySearchResult,
  StoreMemoryInput,
  MemoryStore,
  MemoryScope,
  MemoryAccessOptions,
} from "./types.js";

export { MEMORY_SCOPE_VALUES } from "./types.js";
export { MemoryEngine, EMBEDDING_DIM } from "./engine.js";
export { InMemoryMemoryEngine } from "./in-memory-engine.js";
export { OpenAICompatibleEmbeddingProvider } from "./embeddings.js";
export type {
  EmbeddingProvider,
  OpenAICompatibleEmbeddingOptions,
} from "./embeddings.js";
