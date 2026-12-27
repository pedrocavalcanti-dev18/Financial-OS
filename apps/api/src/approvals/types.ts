/**
 * Tipos e porta de approvals (autorização do proprietário para ações
 * sensíveis — nível VERMELHO).
 */

export type ApprovalStatus = "pending" | "approved" | "rejected";

export interface Approval {
  id: string;
  action: string;
  reason: string;
  taskId: string | null;
  resourceId: string | null;
  requestedBy: string;
  status: ApprovalStatus;
  decidedBy: string | null;
  decisionNote: string | null;
  createdAt: string;
  decidedAt: string | null;
}

export interface CreateApprovalInput {
  action: string;
  reason: string;
  taskId?: string | null;
  resourceId?: string | null;
  requestedBy: string;
}

export interface ApprovalDecision {
  status: "approved" | "rejected";
  decidedBy: string;
  decisionNote?: string;
}

export interface ApprovalRepository {
  create(input: CreateApprovalInput): Promise<Approval>;
  list(limit?: number): Promise<Approval[]>;
  get(id: string): Promise<Approval | undefined>;
  decide(
    id: string,
    decision: ApprovalDecision
  ): Promise<Approval | undefined>;
}
