/**
 * Implementação PostgreSQL de ApprovalRepository.
 */

import type { Pool } from "pg";
import type {
  Approval,
  ApprovalDecision,
  ApprovalRepository,
  ApprovalStatus,
  CreateApprovalInput,
} from "../approvals/types.js";

interface ApprovalRow {
  id: string;
  action: string;
  reason: string;
  task_id: string | null;
  resource_id: string | null;
  requested_by: string;
  status: ApprovalStatus;
  decided_by: string | null;
  decision_note: string | null;
  created_at: Date | string;
  decided_at: Date | string | null;
}

function toIso(value: Date | string): string {
  return value instanceof Date
    ? value.toISOString()
    : new Date(value).toISOString();
}

function mapApproval(row: ApprovalRow): Approval {
  return {
    id: row.id,
    action: row.action,
    reason: row.reason,
    taskId: row.task_id,
    resourceId: row.resource_id,
    requestedBy: row.requested_by,
    status: row.status,
    decidedBy: row.decided_by,
    decisionNote: row.decision_note,
    createdAt: toIso(row.created_at),
    decidedAt: row.decided_at ? toIso(row.decided_at) : null,
  };
}

export class PostgresApprovalRepository implements ApprovalRepository {
  constructor(private readonly pool: Pool) {}

  async create(input: CreateApprovalInput): Promise<Approval> {
    const id = `appr_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
    const result = await this.pool.query<ApprovalRow>(
      `INSERT INTO approvals (id, action, reason, task_id, resource_id, requested_by)
       VALUES ($1, $2, $3, $4, $5, $6)
       RETURNING *`,
      [
        id,
        input.action,
        input.reason,
        input.taskId ?? null,
        input.resourceId ?? null,
        input.requestedBy,
      ]
    );
    return mapApproval(result.rows[0]);
  }

  async list(limit = 100): Promise<Approval[]> {
    const result = await this.pool.query<ApprovalRow>(
      `SELECT * FROM approvals ORDER BY created_at DESC LIMIT $1`,
      [Math.max(1, Math.min(limit, 500))]
    );
    return result.rows.map(mapApproval);
  }

  async get(id: string): Promise<Approval | undefined> {
    const result = await this.pool.query<ApprovalRow>(
      `SELECT * FROM approvals WHERE id = $1`,
      [id]
    );
    return result.rows[0] ? mapApproval(result.rows[0]) : undefined;
  }

  async decide(
    id: string,
    decision: ApprovalDecision
  ): Promise<Approval | undefined> {
    const result = await this.pool.query<ApprovalRow>(
      `UPDATE approvals
       SET status = $2, decided_by = $3, decision_note = $4, decided_at = NOW()
       WHERE id = $1 AND status = 'pending'
       RETURNING *`,
      [id, decision.status, decision.decidedBy, decision.decisionNote ?? null]
    );
    return result.rows[0] ? mapApproval(result.rows[0]) : undefined;
  }
}
