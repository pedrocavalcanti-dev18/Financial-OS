/**
 * @ai-company-os/shared
 * Tipos, constantes e utilitários compartilhados entre frontend, API e pacotes de domínio.
 */

export const APP_NAME = "AI Company OS";
export const APP_VERSION = "0.1.0";

/** Ambientes suportados */
export type Environment = "development" | "staging" | "production";

/** Status de saúde da aplicação */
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

/** Paginação genérica */
export interface PaginationInput {
  page?: number;
  limit?: number;
}

export interface PaginationOutput {
  page: number;
  limit: number;
  total: number;
  totalPages: number;
}

/** Resposta padronizada da API */
export interface ApiResponse<T = unknown> {
  success: boolean;
  data?: T;
  error?: AppError;
  timestamp: string;
}

/** Resultado tipado (sucesso ou falha) */
export interface OkResult<T> {
  ok: true;
  value: T;
}

export interface ErrResult<E> {
  ok: false;
  error: E;
}

export type Result<T, E = AppError> = OkResult<T> | ErrResult<E>;

/** Resultado demonstrativo (identificado claramente como fictício) */
export interface DemoData<T> {
  items: T[];
  isDemo: true;
  message: string;
}

/** Erro padronizado da aplicação */
export interface AppError {
  code: string;
  message: string;
  statusCode: number;
  details?: unknown;
}

/** Resumo de agente (usado em listagens) */
export interface AgentSummary {
  id: string;
  name: string;
  department: string;
  status: string;
  createdAt: string;
}

/** Resumo de tarefa (usado em listagens) */
export interface TaskSummary {
  id: string;
  title: string;
  agentId: string | null;
  status: string;
  createdAt: string;
}

/** Resumo de memória (usado em listagens) */
export interface MemorySummary {
  id: string;
  agentId: string;
  content: string;
  createdAt: string;
}

/** Entrada de criação de agente */
export interface CreateAgentInput {
  name: string;
  department: string;
}

/** Entrada de criação de tarefa */
export interface CreateTaskInput {
  title: string;
  agentId: string | null;
}

/** Entrada de busca de memória */
export interface MemorySearchInput {
  agentId: string;
  query: string;
  limit?: number;
}

/** Resultado de busca semântica de memória */
export interface MemorySearchResult {
  id: string;
  agentId: string;
  content: string;
  similarity: number;
  createdAt: string;
}

/** Constantes de identidade visual */
export const THEME = {
  primary: "#000000", // preto predominante
  secondary: "#047857", // verde esmeralda escuro
  accent: "#10b981", // detalhes verdes discretos
  surface: "#0a0a0a",
  text: "#ffffff",
} as const;

/** Cria uma resposta de sucesso da API */
export function createApiResponse<T>(data: T): ApiResponse<T> {
  return {
    success: true,
    data,
    timestamp: new Date().toISOString(),
  };
}

/** Cria uma resposta de erro da API */
export function createApiError(
  code: string,
  message: string,
  statusCode: number,
  details?: unknown
): ApiResponse<never> {
  return {
    success: false,
    error: { code, message, statusCode, details },
    timestamp: new Date().toISOString(),
  };
}

/** Cria um Result de sucesso */
export function ok<T>(value: T): OkResult<T> {
  return { ok: true, value };
}

/** Cria um Result de erro */
export function err<E>(error: E): ErrResult<E> {
  return { ok: false, error };
}
