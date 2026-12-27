/**
 * Repositórios em memória da API (usuários, auditoria e approvals).
 */

import { randomUUID } from "node:crypto";
import type { User, UserRepository } from "../auth/types.js";
import type { AuditEntry, AuditRepository } from "../audit/types.js";
import type {
  Approval,
  ApprovalDecision,
  ApprovalRepository,
  CreateApprovalInput,
} from "../approvals/types.js";

export class InMemoryUserRepository implements UserRepository {
  private users = new Map<string, User>();

  async count(): Promise<number> {
    return this.users.size;
  }

  async findByEmail(email: string): Promise<User | undefined> {
    return Array.from(this.users.values()).find((u) => u.email === email);
  }

  async findById(id: string): Promise<User | undefined> {
    return this.users.get(id);
  }

  async create(user: User): Promise<User> {
    this.users.set(user.id, { ...user });
    return { ...user };
  }
}

export class InMemoryAuditRepository implements AuditRepository {
  private entries: AuditEntry[] = [];

  async record(
    entry: Omit<AuditEntry, "id" | "createdAt">
  ): Promise<AuditEntry> {
    const full: AuditEntry = {
      ...entry,
      id: `audit_${randomUUID().replace(/-/g, "").slice(0, 12)}`,
      createdAt: new Date().toISOString(),
    };
    this.entries.push(full);
    return full;
  }

  async list(limit = 100): Promise<AuditEntry[]> {
    return [...this.entries]
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
      .slice(0, limit);
  }
}

export class InMemoryApprovalRepository implements ApprovalRepository {
  private approvals = new Map<string, Approval>();

  async create(input: CreateApprovalInput): Promise<Approval> {
    const approval: Approval = {
      id: `appr_${randomUUID().replace(/-/g, "").slice(0, 12)}`,
      action: input.action,
      reason: input.reason,
      taskId: input.taskId ?? null,
      resourceId: input.resourceId ?? null,
      requestedBy: input.requestedBy,
      status: "pending",
      decidedBy: null,
      decisionNote: null,
      createdAt: new Date().toISOString(),
      decidedAt: null,
    };
    this.approvals.set(approval.id, approval);
    return { ...approval };
  }

  async list(limit = 100): Promise<Approval[]> {
    return Array.from(this.approvals.values())
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
      .slice(0, limit)
      .map((a) => ({ ...a }));
  }

  async get(id: string): Promise<Approval | undefined> {
    const approval = this.approvals.get(id);
    return approval ? { ...approval } : undefined;
  }

  async decide(
    id: string,
    decision: ApprovalDecision
  ): Promise<Approval | undefined> {
    const current = this.approvals.get(id);
    if (!current || current.status !== "pending") return undefined;
    const updated: Approval = {
      ...current,
      status: decision.status,
      decidedBy: decision.decidedBy,
      decisionNote: decision.decisionNote ?? null,
      decidedAt: new Date().toISOString(),
    };
    this.approvals.set(id, updated);
    return { ...updated };
  }
}
