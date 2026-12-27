-- AI Company OS — Ordem 003.1: rastreabilidade de execução por solicitante
-- Aditiva e idempotente; preserva seed, IDs e definições existentes.

ALTER TABLE task_executions
  ADD COLUMN IF NOT EXISTS requested_by TEXT NOT NULL DEFAULT 'owner';

CREATE INDEX IF NOT EXISTS idx_task_executions_requested_by
  ON task_executions(requested_by);
