-- AI Company OS — Extensões do PostgreSQL
-- Executa automaticamente na inicialização do container

-- Habilita pgvector para memória vetorial (busca semântica)
CREATE EXTENSION IF NOT EXISTS vector;

-- Habilita uuid-ossp para identificadores únicos
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
