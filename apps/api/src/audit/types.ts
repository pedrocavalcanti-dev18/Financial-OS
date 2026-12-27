/**
 * Tipos e porta de persistência da auditoria básica.
 */

export interface AuditEntry {
  id: string;
  actor: string;
  action: string;
  resourceType: string;
  resourceId: string | null;
  metadata?: Record<string, unknown>;
  createdAt: string;
}

export interface AuditRepository {
  record(entry: Omit<AuditEntry, "id" | "createdAt">): Promise<AuditEntry>;
  list(limit?: number): Promise<AuditEntry[]>;
}
