/**
 * Implementações PostgreSQL de UserRepository e AuditRepository.
 */

import type { Pool } from "pg";
import type { User, UserRepository } from "../auth/types.js";
import type { AuditEntry, AuditRepository } from "../audit/types.js";
import type { UserRole } from "../security/jwt.js";

interface UserRow {
  id: string;
  email: string;
  name: string;
  role: UserRole;
  password_hash: string;
  created_at: Date | string;
}

interface AuditRow {
  id: string;
  actor: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata: Record<string, unknown> | null;
  created_at: Date | string;
}

function toIso(value: Date | string): string {
  return value instanceof Date
    ? value.toISOString()
    : new Date(value).toISOString();
}

function mapUser(row: UserRow): User {
  return {
    id: row.id,
    email: row.email,
    name: row.name,
    role: row.role,
    passwordHash: row.password_hash,
    createdAt: toIso(row.created_at),
  };
}

function mapAudit(row: AuditRow): AuditEntry {
  return {
    id: row.id,
    actor: row.actor,
    action: row.action,
    resourceType: row.resource_type,
    resourceId: row.resource_id,
    metadata: row.metadata ?? undefined,
    createdAt: toIso(row.created_at),
  };
}

export class PostgresUserRepository implements UserRepository {
  constructor(private readonly pool: Pool) {}

  async count(): Promise<number> {
    const result = await this.pool.query<{ count: string }>(
      `SELECT COUNT(*)::text AS count FROM users`
    );
    return Number(result.rows[0]?.count ?? 0);
  }

  async findByEmail(email: string): Promise<User | undefined> {
    const result = await this.pool.query<UserRow>(
      `SELECT * FROM users WHERE email = $1`,
      [email]
    );
    return result.rows[0] ? mapUser(result.rows[0]) : undefined;
  }

  async findById(id: string): Promise<User | undefined> {
    const result = await this.pool.query<UserRow>(
      `SELECT * FROM users WHERE id = $1`,
      [id]
    );
    return result.rows[0] ? mapUser(result.rows[0]) : undefined;
  }

  async create(user: User): Promise<User> {
    const result = await this.pool.query<UserRow>(
      `INSERT INTO users (id, email, name, role, password_hash, created_at)
       VALUES ($1, $2, $3, $4, $5, $6)
       RETURNING *`,
      [
        user.id,
        user.email,
        user.name,
        user.role,
        user.passwordHash,
        user.createdAt,
      ]
    );
    return mapUser(result.rows[0]);
  }
}

export class PostgresAuditRepository implements AuditRepository {
  constructor(private readonly pool: Pool) {}

  async record(
    entry: Omit<AuditEntry, "id" | "createdAt">
  ): Promise<AuditEntry> {
    const id = `audit_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const result = await this.pool.query<AuditRow>(
      `INSERT INTO audit_logs (id, actor, action, resource_type, resource_id, metadata)
       VALUES ($1, $2, $3, $4, $5, $6)
       RETURNING *`,
      [
        id,
        entry.actor,
        entry.action,
        entry.resourceType,
        entry.resourceId,
        entry.metadata ?? null,
      ]
    );
    return mapAudit(result.rows[0]);
  }

  async list(limit = 100): Promise<AuditEntry[]> {
    const result = await this.pool.query<AuditRow>(
      `SELECT * FROM audit_logs ORDER BY created_at DESC LIMIT $1`,
      [Math.max(1, Math.min(limit, 500))]
    );
    return result.rows.map(mapAudit);
  }
}
