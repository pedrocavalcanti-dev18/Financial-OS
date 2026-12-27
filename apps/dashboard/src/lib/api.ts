/**
 * @ai-company-os/dashboard/lib/api
 * Cliente HTTP para a API da AI Company OS.
 *
 * Todas as chamadas vão para o backend (http://localhost:3333 por padrão).
 * Os dados retornados são reais da API; não há dados fictícios neste módulo.
 */

import { clearToken, getToken, notifyAuthChanged } from "@/lib/token";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:3333";

async function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
    ...options,
  });

  if (!res.ok) {
    const errorBody = (await res.json().catch(() => ({}))) as {
      message?: string;
      error?: { message?: string };
    };
    if (
      res.status === 401 &&
      !path.startsWith("/auth/login") &&
      !path.startsWith("/auth/register")
    ) {
      clearToken();
      notifyAuthChanged();
    }
    throw new Error(
      errorBody?.error?.message ??
        errorBody?.message ??
        `Erro ${res.status} ao chamar ${path}`
    );
  }

  return res.json();
}

/** Autenticação */
export interface User {
  id: string;
  email: string;
  name: string;
  role: "admin" | "operator" | "viewer";
  createdAt: string;
}

export interface AuthResult {
  token: string;
  expiresAt: string;
  user: User;
}

export async function login(
  email: string,
  password: string
): Promise<AuthResult> {
  const res = await request<ApiResponse<AuthResult>>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao autenticar");
  }
  return res.data;
}

export async function registerFirstAdmin(input: {
  email: string;
  password: string;
  name?: string;
}): Promise<User> {
  const res = await request<ApiResponse<User>>("/auth/register", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao registrar administrador");
  }
  return res.data;
}

export async function getMe(): Promise<User> {
  const res = await request<ApiResponse<User>>("/auth/me");
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Sessão inválida");
  }
  return res.data;
}

interface ApiResponse<T> {
  success: boolean;
  data?: T;
  error?: { code: string; message: string; statusCode: number; details?: unknown };
  timestamp: string;
}

/** Agentes */
export type AgentStatus =
  | "CREATED"
  | "IDLE"
  | "WORKING"
  | "WAITING"
  | "REVIEW"
  | "PAUSED"
  | "ERROR"
  | "DISABLED";

export interface AgentModelConfig {
  provider?: string;
  model: string;
  effort?: "off" | "low" | "medium" | "high" | "max";
}

export interface AgentLimits {
  maxTurns?: number;
  timeoutMs?: number;
  maxAttempts?: number;
  maxDepth?: number;
  maxConcurrentTasks?: number;
}

export interface Agent {
  id: string;
  name: string;
  role: string;
  title: string;
  department: string;
  description: string;
  objective: string;
  responsibilities: string[];
  instructions: string;
  instructionsVersion: number;
  level: number;
  reportsTo: string | null;
  allowedTools: string[];
  memoryScopes: string[];
  model: AgentModelConfig;
  limits: AgentLimits;
  status: AgentStatus;
  sessionId?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface CreateAgentInput {
  id?: string;
  name: string;
  role: string;
  title?: string;
  department: string;
  description?: string;
  objective?: string;
  responsibilities?: string[];
  instructions?: string;
  reportsTo?: string | null;
  allowedTools?: string[];
  memoryScopes?: string[];
  model?: Partial<AgentModelConfig>;
  limits?: AgentLimits;
  level?: 1 | 2 | 3;
  status?: AgentStatus;
}

export interface UpdateAgentInput {
  name?: string;
  role?: string;
  title?: string;
  department?: string;
  description?: string;
  objective?: string;
  responsibilities?: string[];
  reportsTo?: string | null;
  allowedTools?: string[];
  memoryScopes?: string[];
  model?: Partial<AgentModelConfig>;
  limits?: AgentLimits;
  level?: 1 | 2 | 3;
}

export async function listAgents(): Promise<Agent[]> {
  const res = await request<ApiResponse<Agent[]>>("/agents");
  return res.data ?? [];
}

export async function getAgentById(id: string): Promise<Agent> {
  const res = await request<ApiResponse<Agent>>(
    `/agents/${encodeURIComponent(id)}`
  );
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Agente não encontrado");
  }
  return res.data;
}

export async function createAgent(input: CreateAgentInput): Promise<Agent> {
  const res = await request<ApiResponse<Agent>>("/agents", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao criar agente");
  }
  return res.data;
}

export async function startAgent(id: string): Promise<Agent> {
  const res = await request<ApiResponse<Agent>>(`/agents/${id}/start`, {
    method: "POST",
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao iniciar agente");
  }
  return res.data;
}

export async function stopAgent(id: string): Promise<Agent> {
  const res = await request<ApiResponse<Agent>>(`/agents/${id}/stop`, {
    method: "POST",
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao parar agente");
  }
  return res.data;
}

export async function deleteAgent(id: string): Promise<void> {
  await request<ApiResponse<never>>(`/agents/${id}`, { method: "DELETE" });
}

/** Tarefas / delegações */
export type TaskStatus =
  | "pending"
  | "running"
  | "completed"
  | "failed"
  | "blocked"
  | "cancelled";

export interface Task {
  id: string;
  title: string;
  description?: string;
  objective?: string;
  expectedFormat?: string;
  requestedBy: string;
  agentId: string | null;
  priority: "low" | "medium" | "high" | "critical";
  status: TaskStatus;
  result?: string;
  error?: string;
  evidence?: Array<Record<string, unknown>>;
  parentId: string | null;
  rootId: string | null;
  depth: number;
  attempts: number;
  maxAttempts: number;
  idempotencyKey: string | null;
  dependencies: string[];
  deadline?: string;
  createdAt: string;
  updatedAt: string;
}

export interface CreateTaskInput {
  title: string;
  description?: string;
  objective?: string;
  expectedFormat?: string;
  agentId: string | null;
  priority?: "low" | "medium" | "high" | "critical";
  parentId?: string | null;
  dependencies?: string[];
  maxAttempts?: number;
}

export async function listTasks(): Promise<Task[]> {
  const res = await request<ApiResponse<Task[]>>("/tasks");
  return res.data ?? [];
}

export async function createTask(input: CreateTaskInput): Promise<Task> {
  const res = await request<ApiResponse<Task>>("/tasks", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao criar tarefa");
  }
  return res.data;
}

export async function executeTask(id: string): Promise<{ status: string; result?: string; error?: string }> {
  const res = await request<ApiResponse<{ status: string; result?: string; error?: string }>>(
    `/tasks/${id}/execute`,
    { method: "POST" }
  );
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao executar tarefa");
  }
  return res.data;
}

export async function getTask(id: string): Promise<Task> {
  const res = await request<ApiResponse<Task>>(`/tasks/${id}`);
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao obter tarefa");
  }
  return res.data;
}

/** Modelos */
export interface ModelRoute {
  id: string;
  provider: string;
  model: string;
  agentId: string;
  department?: string;
  priority: number;
  createdAt: string;
}

export interface RegisterModelRouteInput {
  provider: string;
  model: string;
  agentId: string;
  department?: string;
  priority?: number;
}

export async function listModelRoutes(): Promise<ModelRoute[]> {
  const res = await request<ApiResponse<ModelRoute[]>>("/models/routes");
  return res.data ?? [];
}

export async function registerModelRoute(
  input: RegisterModelRouteInput
): Promise<ModelRoute> {
  const res = await request<ApiResponse<ModelRoute>>("/models/routes", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao registrar rota de modelo");
  }
  return res.data;
}

/** Memória */
export interface MemoryEntry {
  id: string;
  agentId: string;
  content: string;
  similarity?: number;
  scope?: string;
  department?: string;
  projectId?: string;
  source?: string;
  confidence?: number;
  context?: Record<string, unknown>;
  createdAt: string;
}

export interface MemorySearchInput {
  agentId: string;
  query: string;
  limit?: number;
}

export async function listMemories(
  agentId: string,
  scopes?: string[]
): Promise<MemoryEntry[]> {
  const query = scopes?.length ? `?scopes=${encodeURIComponent(scopes.join(","))}` : "";
  const res = await request<ApiResponse<MemoryEntry[]>>(
    `/memory/${encodeURIComponent(agentId)}${query}`
  );
  return res.data ?? [];
}

export async function searchMemory(input: MemorySearchInput): Promise<MemoryEntry[]> {
  const res = await request<ApiResponse<MemoryEntry[]>>("/memory/search", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return res.data ?? [];
}

export async function storeMemory(input: {
  agentId: string;
  content: string;
  embedding: number[];
}): Promise<MemoryEntry> {
  const res = await request<ApiResponse<MemoryEntry>>("/memory", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao armazenar memória");
  }
  return res.data;
}

/** Saúde */
export interface HealthStatus {
  status: "ok" | "degraded" | "down";
  timestamp: string;
  persistence?: "postgres" | "memory";
  adapter?: string;
  services: {
    api: "ok" | "down";
    database: "ok" | "down";
    redis: "ok" | "down";
  };
}

export async function getHealth(): Promise<HealthStatus> {
  const res = await fetch(`${API_BASE}/health`, { cache: "no-store" });
  const body = (await res.json().catch(() => null)) as HealthStatus | null;
  if (body && typeof body.status === "string" && body.services) {
    return body;
  }
  throw new Error(`Erro ${res.status} ao consultar /health`);
}

/** Ordem 003 — administração/hierarquia de agentes */
export async function updateAgent(
  id: string,
  input: UpdateAgentInput
): Promise<Agent> {
  const res = await request<ApiResponse<Agent>>(`/agents/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao atualizar agente");
  }
  return res.data;
}

export async function updateAgentInstructions(
  id: string,
  instructions: string
): Promise<Agent> {
  const res = await request<ApiResponse<Agent>>(
    `/agents/${encodeURIComponent(id)}/instructions`,
    { method: "PUT", body: JSON.stringify({ instructions }) }
  );
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao atualizar instruções");
  }
  return res.data;
}

export async function setAgentStatusAction(
  id: string,
  action: "pause" | "activate" | "disable"
): Promise<Agent> {
  const res = await request<ApiResponse<Agent>>(
    `/agents/${encodeURIComponent(id)}/${action}`,
    { method: "POST" }
  );
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao alterar status");
  }
  return res.data;
}

export interface AgentHistoryEntry {
  id: string;
  action: string;
  actor: string;
  details?: unknown;
  createdAt: string;
}

export interface AgentInstructionVersion {
  id: string;
  version: number;
  instructions: string;
  createdBy: string;
  createdAt: string;
}

export async function listAgentHistory(id: string): Promise<AgentHistoryEntry[]> {
  const res = await request<ApiResponse<AgentHistoryEntry[]>>(
    `/agents/${encodeURIComponent(id)}/history`
  );
  return res.data ?? [];
}

export async function listAgentInstructionVersions(
  id: string
): Promise<AgentInstructionVersion[]> {
  const res = await request<ApiResponse<AgentInstructionVersion[]>>(
    `/agents/${encodeURIComponent(id)}/instruction-versions`
  );
  return res.data ?? [];
}

export async function listAgentTasks(id: string): Promise<Task[]> {
  const res = await request<ApiResponse<Task[]>>(
    `/agents/${encodeURIComponent(id)}/tasks`
  );
  return res.data ?? [];
}

/** Tarefas: árvore, histórico, mensagens e cancelamento */
export interface TaskTreeNode {
  task: Task;
  children: TaskTreeNode[];
}

export interface TaskMessage {
  id: string;
  taskId: string;
  fromAgentId: string;
  toAgentId: string;
  type: string;
  content: string;
  createdAt: string;
}

export async function getTaskTree(id: string): Promise<TaskTreeNode> {
  const res = await request<ApiResponse<TaskTreeNode>>(
    `/tasks/${encodeURIComponent(id)}/tree`
  );
  if (!res.success || !res.data) throw new Error("Erro ao obter árvore da tarefa");
  return res.data;
}

export interface TaskExecution {
  id: string;
  taskId: string;
  agentId: string | null;
  requestedBy: string;
  status: TaskStatus;
  startedAt: string;
  completedAt?: string;
  result?: string;
  error?: string;
  sessionId?: string;
  adapter?: string;
  usage?: Record<string, unknown>;
  durationMs?: number;
  stopReason?: string;
  subtype?: string;
  evidence?: Array<Record<string, unknown>>;
}

export interface TaskHistoryEntry {
  id: string;
  taskId: string;
  event: string;
  actor: string;
  data?: unknown;
  createdAt: string;
}

export async function listTaskExecutions(id: string): Promise<TaskExecution[]> {
  const res = await request<ApiResponse<TaskExecution[]>>(
    `/tasks/${encodeURIComponent(id)}/executions`
  );
  return res.data ?? [];
}

export async function listTaskHistory(id: string): Promise<TaskHistoryEntry[]> {
  const res = await request<ApiResponse<TaskHistoryEntry[]>>(
    `/tasks/${encodeURIComponent(id)}/history`
  );
  return res.data ?? [];
}

export async function listTaskMessages(id: string): Promise<TaskMessage[]> {
  const res = await request<ApiResponse<TaskMessage[]>>(
    `/tasks/${encodeURIComponent(id)}/messages`
  );
  return res.data ?? [];
}

export async function cancelTask(id: string): Promise<Task> {
  const res = await request<ApiResponse<Task>>(
    `/tasks/${encodeURIComponent(id)}/cancel`,
    { method: "POST" }
  );
  if (!res.success || !res.data) throw new Error(res.error?.message ?? "Erro ao cancelar");
  return res.data;
}

/** Ordens do proprietário */
export interface OrderResult {
  orderId: string;
  status: "completed";
  report: string;
  verdict: "approved" | "rejected" | "unknown";
  tasks: Task[];
}

export async function createOrder(input: {
  request: string;
  idempotencyKey?: string;
  priority?: "low" | "medium" | "high" | "critical";
}): Promise<OrderResult> {
  const res = await request<ApiResponse<OrderResult>>("/orders", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao processar ordem");
  }
  return res.data;
}

/** Approvals (ações sensíveis — nível VERMELHO) */
export interface Approval {
  id: string;
  action: string;
  reason: string;
  taskId: string | null;
  resourceId: string | null;
  requestedBy: string;
  status: "pending" | "approved" | "rejected";
  decidedBy: string | null;
  decisionNote: string | null;
  createdAt: string;
  decidedAt: string | null;
}

export async function listApprovals(): Promise<Approval[]> {
  const res = await request<ApiResponse<Approval[]>>("/approvals");
  return res.data ?? [];
}

export async function createApprovalRequest(input: {
  action: string;
  reason: string;
  taskId?: string | null;
}): Promise<Approval> {
  const res = await request<ApiResponse<Approval>>("/approvals", {
    method: "POST",
    body: JSON.stringify(input),
  });
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao solicitar aprovação");
  }
  return res.data;
}

export async function decideApproval(
  id: string,
  decision: "approved" | "rejected",
  note?: string
): Promise<Approval> {
  const res = await request<ApiResponse<Approval>>(
    `/approvals/${encodeURIComponent(id)}/decide`,
    { method: "POST", body: JSON.stringify({ decision, note }) }
  );
  if (!res.success || !res.data) {
    throw new Error(res.error?.message ?? "Erro ao decidir approval");
  }
  return res.data;
}
