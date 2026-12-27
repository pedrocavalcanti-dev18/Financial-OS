-- AI Company OS — Ordem 003: sistema multiagente
-- Estende as tabelas da Ordem 002 de forma aditiva e idempotente.

-- ===========================================================================
-- agents: registro completo, hierarquia, instruções versionadas, limites
-- ===========================================================================
ALTER TABLE agents ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'Agent';
ALTER TABLE agents ADD COLUMN IF NOT EXISTS title TEXT NOT NULL DEFAULT '';
ALTER TABLE agents ADD COLUMN IF NOT EXISTS description TEXT NOT NULL DEFAULT '';
ALTER TABLE agents ADD COLUMN IF NOT EXISTS objective TEXT NOT NULL DEFAULT '';
ALTER TABLE agents ADD COLUMN IF NOT EXISTS responsibilities JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS instructions TEXT NOT NULL DEFAULT '';
ALTER TABLE agents ADD COLUMN IF NOT EXISTS instructions_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS level INTEGER NOT NULL DEFAULT 1;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS reports_to TEXT REFERENCES agents(id) ON DELETE SET NULL;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS allowed_tools JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS memory_scopes JSONB NOT NULL DEFAULT '["individual","department"]'::jsonb;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS model_config JSONB NOT NULL DEFAULT '{"model":"deepseek/deepseek-v4.1-flash","effort":"low"}'::jsonb;
ALTER TABLE agents ADD COLUMN IF NOT EXISTS limits JSONB NOT NULL DEFAULT '{}'::jsonb;

ALTER TABLE agents DROP CONSTRAINT IF EXISTS agents_status_check;
UPDATE agents SET status = CASE status
  WHEN 'idle' THEN 'IDLE'
  WHEN 'running' THEN 'WORKING'
  WHEN 'stopped' THEN 'PAUSED'
  WHEN 'error' THEN 'ERROR'
  ELSE UPPER(status)
END;
ALTER TABLE agents ADD CONSTRAINT agents_status_check
  CHECK (status IN ('CREATED','IDLE','WORKING','WAITING','REVIEW','PAUSED','ERROR','DISABLED'));

CREATE INDEX IF NOT EXISTS idx_agents_reports_to ON agents(reports_to);

CREATE TABLE IF NOT EXISTS agent_history (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  action TEXT NOT NULL,
  actor TEXT NOT NULL,
  details JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_agent_history_agent_id
  ON agent_history(agent_id, created_at DESC);

CREATE TABLE IF NOT EXISTS agent_instruction_versions (
  id TEXT PRIMARY KEY,
  agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  instructions TEXT NOT NULL,
  created_by TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (agent_id, version)
);

-- ===========================================================================
-- tasks: delegação, prioridade, dependências, idempotência, evidências
-- ===========================================================================
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS description TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS objective TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS expected_format TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS requested_by TEXT NOT NULL DEFAULT 'owner';
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS priority TEXT NOT NULL DEFAULT 'medium';
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS evidence JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS parent_id TEXT REFERENCES tasks(id) ON DELETE SET NULL;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS root_id TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS depth INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS max_attempts INTEGER NOT NULL DEFAULT 2;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS dependencies JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS deadline TIMESTAMPTZ;

ALTER TABLE tasks DROP CONSTRAINT IF EXISTS tasks_status_check;
ALTER TABLE tasks ADD CONSTRAINT tasks_status_check
  CHECK (status IN ('pending','running','completed','failed','blocked','cancelled'));

CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_idempotency_key
  ON tasks(idempotency_key) WHERE idempotency_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_tasks_parent_id ON tasks(parent_id);
CREATE INDEX IF NOT EXISTS idx_tasks_root_id ON tasks(root_id);

CREATE TABLE IF NOT EXISTS task_history (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  event TEXT NOT NULL,
  actor TEXT NOT NULL,
  data JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_task_history_task_id
  ON task_history(task_id, created_at DESC);

ALTER TABLE task_executions ADD COLUMN IF NOT EXISTS session_id TEXT;
ALTER TABLE task_executions ADD COLUMN IF NOT EXISTS adapter TEXT;
ALTER TABLE task_executions ADD COLUMN IF NOT EXISTS usage JSONB;
ALTER TABLE task_executions ADD COLUMN IF NOT EXISTS duration_ms INTEGER;
ALTER TABLE task_executions ADD COLUMN IF NOT EXISTS stop_reason TEXT;
ALTER TABLE task_executions ADD COLUMN IF NOT EXISTS subtype TEXT;
ALTER TABLE task_executions ADD COLUMN IF NOT EXISTS evidence JSONB NOT NULL DEFAULT '[]'::jsonb;

ALTER TABLE task_executions DROP CONSTRAINT IF EXISTS task_executions_status_check;
ALTER TABLE task_executions ADD CONSTRAINT task_executions_status_check
  CHECK (status IN ('pending','running','completed','failed','blocked','cancelled'));

-- ===========================================================================
-- comunicação entre agentes (vinculada à tarefa)
-- ===========================================================================
CREATE TABLE IF NOT EXISTS agent_messages (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  from_agent_id TEXT NOT NULL,
  to_agent_id TEXT NOT NULL,
  type TEXT NOT NULL CHECK (
    type IN (
      'info_request','progress','blocker','result','review_request',
      'authorization_request','decision','escalation'
    )
  ),
  content TEXT NOT NULL,
  metadata JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_agent_messages_task_id
  ON agent_messages(task_id, created_at ASC);

-- ===========================================================================
-- approvals (ações sensíveis — nível VERMELHO)
-- ===========================================================================
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY,
  action TEXT NOT NULL,
  reason TEXT NOT NULL,
  task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
  resource_id TEXT,
  requested_by TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','approved','rejected')),
  decided_by TEXT,
  decision_note TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  decided_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status, created_at DESC);

-- ===========================================================================
-- memória com escopos e metadados
-- ===========================================================================
ALTER TABLE agent_memories ADD COLUMN IF NOT EXISTS scope TEXT NOT NULL DEFAULT 'individual';
ALTER TABLE agent_memories ADD COLUMN IF NOT EXISTS department TEXT;
ALTER TABLE agent_memories ADD COLUMN IF NOT EXISTS project_id TEXT;
ALTER TABLE agent_memories ADD COLUMN IF NOT EXISTS source TEXT;
ALTER TABLE agent_memories ADD COLUMN IF NOT EXISTS confidence REAL;
ALTER TABLE agent_memories ADD COLUMN IF NOT EXISTS context JSONB;

ALTER TABLE agent_memories DROP CONSTRAINT IF EXISTS agent_memories_scope_check;
ALTER TABLE agent_memories ADD CONSTRAINT agent_memories_scope_check
  CHECK (scope IN ('individual','department','project','shared'));

CREATE INDEX IF NOT EXISTS idx_agent_memories_scope ON agent_memories(scope);
