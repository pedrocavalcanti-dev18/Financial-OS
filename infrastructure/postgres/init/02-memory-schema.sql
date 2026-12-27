-- AI Company OS — Schema inicial da camada de memória (pgvector)
-- Executa automaticamente na inicialização do container.
-- Consistente com MemoryEngine.ensureSchema() em packages/memory-engine.

CREATE TABLE IF NOT EXISTS agent_memories (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL,
  content TEXT NOT NULL,
  embedding vector(1536),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_agent_memories_agent_id
  ON agent_memories(agent_id);

CREATE INDEX IF NOT EXISTS idx_agent_memories_embedding
  ON agent_memories USING ivfflat (embedding vector_cosine_ops)
  WITH (lists = 100);
