-- =============================================================================
-- Finance OS — Hardening de Segurança e Storage Privado no Supabase (Ordem 016)
-- Executar no SQL Editor do Supabase APÓS restaurar o schema `finance`.
-- Idempotente: pode ser executado mais de uma vez com segurança.
-- =============================================================================

-- 1. Revogar qualquer acesso direto de `anon` e `authenticated` ao schema `finance`
--    (O frontend nunca acessa o Supabase diretamente; apenas o backend FastAPI no Render.)
REVOKE ALL ON SCHEMA finance FROM PUBLIC;
REVOKE ALL ON SCHEMA finance FROM anon, authenticated;
REVOKE ALL ON ALL TABLES IN SCHEMA finance FROM anon, authenticated;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA finance FROM anon, authenticated;

-- 2. Habilitar Row Level Security (RLS) como defesa em profundidade em todas as tabelas
--    Sem policies para `anon`/`authenticated`, qualquer tentativa via PostgREST é bloqueada.
ALTER TABLE finance.app_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.user_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.email_verification_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.password_reset_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.pix_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.receipt_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.financial_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.exports ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.debts ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.debt_installments ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.debt_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.monthly_spreadsheets ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.workspace_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance.workspace_invitations ENABLE ROW LEVEL SECURITY;

-- 3. Criar buckets 100% PRIVADOS no Supabase Storage (public = false)
INSERT INTO storage.buckets (id, name, public, file_size_limit)
VALUES
  ('finance-documents', 'finance-documents', false, 10485760),
  ('finance-avatars',   'finance-avatars',   false, 2097152),
  ('finance-exports',   'finance-exports',   false, 20971520)
ON CONFLICT (id) DO UPDATE
SET public = false;
