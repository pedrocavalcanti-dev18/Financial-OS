/**
 * Cliente HTTP da API financeira através do proxy same-origin do Next.js
 * (/api/backend/* -> FastAPI local /api/v1/*, server-side).
 * Sessão em cookies HttpOnly emitidos pelo backend; CSRF via cookie/header
 * X-CSRF-Token em requisições mutáveis. Tokens não são armazenados no browser.
 */

const API_PREFIX = "/api/backend";
const CSRF_COOKIE = "finance_csrf_token";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export const FINANCE_AUTH_EVENT = "finance:auth-changed";
export const FINANCE_WORKSPACE_EVENT = "finance:workspace-changed";

let _activeWorkspaceId: string | null = null;

export function setActiveWorkspaceHeader(workspaceId: string | null): void {
  _activeWorkspaceId = workspaceId;
}

export function getActiveWorkspaceHeader(): string | null {
  return _activeWorkspaceId;
}

export type FinanceRole = "admin" | "operator" | "viewer";
export type ThemePreference = "light" | "dark";
export type AccountStatus =
  | "pending_verification"
  | "active"
  | "blocked"
  | "inactive";

export interface FinanceUser {
  id: string;
  email: string;
  name: string;
  role: FinanceRole;
  is_active: boolean;
  account_status: AccountStatus;
  email_verified_at: string | null;
  is_blocked: boolean;
  last_login_at: string | null;
  created_at: string;
  theme_preference?: ThemePreference;
  has_avatar?: boolean;
}

export interface FinanceAdminUser extends FinanceUser {
  failed_login_attempts: number;
  locked_until: string | null;
  active_sessions: number;
}

export interface FinanceHealth {
  status: "ok" | "degraded";
  timestamp: string;
  service: string;
  version: string;
  services: {
    api: "ok" | "down";
    database: "ok" | "down";
  };
  database_schema: string;
  schema_ready: boolean;
}

export interface FinanceTokens {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  csrf_token: string;
  user: FinanceUser;
}

export interface RegistrationResponse {
  message: string;
  email: string;
  verification_required: boolean;
  email_delivery: "smtp" | "dev_outbox" | string;
}

export interface VerifyEmailResponse {
  message: string;
  user: FinanceUser;
}

export interface GenericEmailResponse {
  message: string;
  email_delivery: string;
}

export interface MessageResponse {
  ok: boolean;
  message: string;
}

export interface RevokeSessionsResponse {
  ok: boolean;
  message: string;
  revoked_count: number;
}

export interface AccessHistoryEntry {
  id: number;
  action: string;
  created_at: string;
  ip_address: string | null;
  user_agent: string | null;
  metadata: Record<string, unknown> | null;
}

export interface AccessHistoryResponse {
  user_id: string;
  email: string;
  events: AccessHistoryEntry[];
}

export class FinanceApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code: string) {
    super(message);
    this.name = "FinanceApiError";
    this.status = status;
    this.code = code;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const prefix = `${name}=`;
  const found = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(prefix));
  return found ? decodeURIComponent(found.slice(prefix.length)) : null;
}

export function getCsrfToken(): string | null {
  return readCookie(CSRF_COOKIE);
}

export function notifyFinanceAuthChanged(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(FINANCE_AUTH_EVENT));
}

async function parseResponse<T>(res: Response): Promise<T> {
  const text = await res.text();
  let body: unknown = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!res.ok) {
    const errorBody = body as {
      error?: { code?: string; message?: string };
    } | null;
    throw new FinanceApiError(
      errorBody?.error?.message ?? `Erro ${res.status} na API financeira`,
      res.status,
      errorBody?.error?.code ?? "HTTP_ERROR"
    );
  }
  return body as T;
}

async function rawFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers ?? {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!SAFE_METHODS.has(method)) {
    const csrf = getCsrfToken();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  if (_activeWorkspaceId && !headers.has("X-Workspace-ID")) {
    headers.set("X-Workspace-ID", _activeWorkspaceId);
  }
  try {
    return await fetch(`${API_PREFIX}${path}`, {
      ...options,
      headers,
      credentials: "include",
      cache: "no-store",
    });
  } catch {
    throw new FinanceApiError(
      "Não foi possível conectar à API financeira",
      0,
      "NETWORK_ERROR"
    );
  }
}

let refreshPromise: Promise<boolean> | null = null;

async function rotateSession(): Promise<boolean> {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    const csrf = getCsrfToken();
    const headers: Record<string, string> = {};
    if (csrf) headers["X-CSRF-Token"] = csrf;
    try {
      const res = await fetch(`${API_PREFIX}/auth/refresh`, {
        method: "POST",
        headers,
        credentials: "include",
        cache: "no-store",
      });
      return res.ok;
    } catch {
      return false;
    }
  })();
  try {
    return await refreshPromise;
  } finally {
    refreshPromise = null;
  }
}

const NO_REFRESH_PATHS = [
  "/auth/login",
  "/auth/logout",
  "/auth/refresh",
  "/auth/register",
  "/auth/verify-email",
  "/auth/resend-verification",
  "/auth/forgot-password",
  "/auth/reset-password",
];

async function apiFetch(
  path: string,
  options: RequestInit = {},
  retryOn401 = true
): Promise<Response> {
  let res = await rawFetch(path, options);
  if (
    res.status === 401 &&
    retryOn401 &&
    !NO_REFRESH_PATHS.some((prefix) => path.startsWith(prefix))
  ) {
    const rotated = await rotateSession();
    if (rotated) {
      res = await rawFetch(path, options);
    }
    if (res.status === 401) {
      notifyFinanceAuthChanged();
    }
  }
  return res;
}

async function authenticatedFetch(
  path: string,
  options: RequestInit = {}
): Promise<Response> {
  return apiFetch(path, options);
}

export async function getSystemStatus(): Promise<FinanceHealth> {
  const res = await authenticatedFetch("/system/status");
  return parseResponse<FinanceHealth>(res);
}

export async function getFinanceHealth(): Promise<FinanceHealth> {
  const res = await rawFetch("/health", { method: "GET" });
  const text = await res.text();
  let body: FinanceHealth | null = null;
  try {
    body = text ? (JSON.parse(text) as FinanceHealth) : null;
  } catch {
    body = null;
  }
  if (body && typeof body.status === "string") return body;
  throw new FinanceApiError(
    `Resposta inválida do health check (HTTP ${res.status})`,
    res.status,
    "INVALID_HEALTH_RESPONSE"
  );
}

/* ----------------------------- Autenticação ----------------------------- */

export async function financeLogin(
  email: string,
  password: string
): Promise<FinanceTokens> {
  const res = await apiFetch(
    "/auth/login",
    {
      method: "POST",
      body: JSON.stringify({ email, password }),
    },
    false
  );
  return parseResponse<FinanceTokens>(res);
}

export async function financeLogout(): Promise<void> {
  try {
    await apiFetch("/auth/logout", { method: "POST" }, false);
  } catch {
    // logout local é concluído pelo AuthProvider
  }
}

export async function getFinanceMe(): Promise<FinanceUser> {
  const res = await authenticatedFetch("/auth/me");
  return parseResponse<FinanceUser>(res);
}

export async function registerAccount(input: {
  name: string;
  email: string;
  password: string;
  password_confirmation: string;
  accept_terms: boolean;
  accept_privacy: boolean;
}): Promise<RegistrationResponse> {
  const res = await apiFetch(
    "/auth/register",
    { method: "POST", body: JSON.stringify(input) },
    false
  );
  return parseResponse<RegistrationResponse>(res);
}

export async function verifyEmail(
  email: string,
  code: string
): Promise<VerifyEmailResponse> {
  const res = await apiFetch(
    "/auth/verify-email",
    { method: "POST", body: JSON.stringify({ email, code }) },
    false
  );
  return parseResponse<VerifyEmailResponse>(res);
}

export async function resendVerification(
  email: string
): Promise<RegistrationResponse> {
  const res = await apiFetch(
    "/auth/resend-verification",
    { method: "POST", body: JSON.stringify({ email }) },
    false
  );
  return parseResponse<RegistrationResponse>(res);
}

export async function forgotPassword(
  email: string
): Promise<GenericEmailResponse> {
  const res = await apiFetch(
    "/auth/forgot-password",
    { method: "POST", body: JSON.stringify({ email }) },
    false
  );
  return parseResponse<GenericEmailResponse>(res);
}

export async function resetPassword(
  token: string,
  password: string,
  password_confirmation: string
): Promise<MessageResponse> {
  const res = await apiFetch(
    "/auth/reset-password",
    {
      method: "POST",
      body: JSON.stringify({ token, password, password_confirmation }),
    },
    false
  );
  return parseResponse<MessageResponse>(res);
}

export async function changePassword(input: {
  current_password: string;
  new_password: string;
  new_password_confirmation: string;
}): Promise<MessageResponse> {
  const res = await authenticatedFetch("/auth/change-password", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return parseResponse<MessageResponse>(res);
}

/* ----------------------- Administração de usuários ----------------------- */

export async function listFinanceUsers(): Promise<FinanceAdminUser[]> {
  const res = await authenticatedFetch("/users");
  return parseResponse<FinanceAdminUser[]>(res);
}

export async function getFinanceUser(id: string): Promise<FinanceAdminUser> {
  const res = await authenticatedFetch(`/users/${id}`);
  return parseResponse<FinanceAdminUser>(res);
}

export async function updateFinanceUserRole(
  id: string,
  role: FinanceRole
): Promise<FinanceAdminUser> {
  const res = await authenticatedFetch(`/users/${id}/role`, {
    method: "PATCH",
    body: JSON.stringify({ role }),
  });
  return parseResponse<FinanceAdminUser>(res);
}

export async function blockFinanceUser(
  id: string,
  reason?: string
): Promise<FinanceAdminUser> {
  const res = await authenticatedFetch(`/users/${id}/block`, {
    method: "POST",
    body: JSON.stringify({ reason: reason ?? null }),
  });
  return parseResponse<FinanceAdminUser>(res);
}

export async function unblockFinanceUser(id: string): Promise<FinanceAdminUser> {
  const res = await authenticatedFetch(`/users/${id}/unblock`, {
    method: "POST",
    body: JSON.stringify({}),
  });
  return parseResponse<FinanceAdminUser>(res);
}

export async function revokeFinanceUserSessions(
  id: string
): Promise<RevokeSessionsResponse> {
  const res = await authenticatedFetch(`/users/${id}/revoke-sessions`, {
    method: "POST",
    body: JSON.stringify({}),
  });
  return parseResponse<RevokeSessionsResponse>(res);
}

export async function getFinanceUserHistory(
  id: string,
  limit = 100
): Promise<AccessHistoryResponse> {
  const res = await authenticatedFetch(`/users/${id}/history?limit=${limit}`);
  return parseResponse<AccessHistoryResponse>(res);
}

/* ----------------------------- Documentos/OCR ----------------------------- */

export interface DocumentSummary {
  id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  page_count: number | null;
  status: string;
  uploaded_by: string | null;
  uploaded_by_name?: string | null;
  deleted_at?: string | null;
  deleted_by_user_id?: string | null;
  deleted_by_name?: string | null;
  processed_at: string | null;
  processing_duration_ms: number | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  review_status: string | null;
  extracted_amount: string | null;
  transaction_id: string | null;
  financial_entry_id?: string | null;
  financial_entry_status?: string | null;
  financial_entry_exported_at?: string | null;
  suggested_movement_type?: "pix_received" | "pix_sent" | null;
}

export interface ExtractedFields {
  amount: string | null;
  date: string | null;
  time: string | null;
  timezone: string | null;
  occurred_at: string | null;
  payer_name: string | null;
  receiver_name: string | null;
  financial_institution: string | null;
  transaction_id: string | null;
  end_to_end_id: string | null;
  description: string | null;
  document_type: string;
}

export interface ExtractionResult {
  receipt_id: string;
  review_status: string;
  fields: ExtractedFields;
  missing_fields: string[];
  alerts: string[];
  confidence: Record<string, number | null>;
  ocr_overall_confidence: number | null;
  ocr_text: string | null;
  metadata: Record<string, unknown>;
  processed_at: string | null;
  confirmed_by: string | null;
  confirmed_by_name: string | null;
  confirmed_at: string | null;
}

export interface DocumentDetail extends DocumentSummary {
  extraction: ExtractionResult | null;
}

export interface DocumentStatus {
  id: string;
  status: string;
  error_message: string | null;
  processed_at: string | null;
  processing_duration_ms: number | null;
  updated_at: string;
  review_status: string | null;
  missing_fields: string[];
  alerts: string[];
}

export interface DocumentFilters {
  status?: string;
  reviewStatus?: string;
  dateFrom?: string;
  dateTo?: string;
  includeDeleted?: boolean;
}

export interface DocumentReviewInput {
  amount?: string | null;
  date?: string | null;
  time?: string | null;
  timezone?: string | null;
  payer_name?: string | null;
  receiver_name?: string | null;
  financial_institution?: string | null;
  transaction_id?: string | null;
  end_to_end_id?: string | null;
  description?: string | null;
}

export interface DocumentHistoryEvent {
  id: number;
  action: string;
  actor_user_id: string | null;
  actor_email: string | null;
  actor_name: string | null;
  created_at: string;
  before_data: Record<string, unknown> | null;
  after_data: Record<string, unknown> | null;
}

export interface DocumentHistoryResponse {
  document_id: string;
  receipt_id: string;
  events: DocumentHistoryEvent[];
}

export async function listDocuments(
  filters: DocumentFilters = {}
): Promise<DocumentSummary[]> {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.reviewStatus) params.set("review_status", filters.reviewStatus);
  if (filters.dateFrom) params.set("date_from", filters.dateFrom);
  if (filters.dateTo) params.set("date_to", filters.dateTo);
  if (filters.includeDeleted) params.set("include_deleted", "true");
  const query = params.toString();
  const res = await authenticatedFetch(`/documents${query ? `?${query}` : ""}`);
  return parseResponse<DocumentSummary[]>(res);
}

export async function getDocument(id: string): Promise<DocumentDetail> {
  const res = await authenticatedFetch(`/documents/${id}`);
  return parseResponse<DocumentDetail>(res);
}

export async function getDocumentStatus(id: string): Promise<DocumentStatus> {
  const res = await authenticatedFetch(`/documents/${id}/status`);
  return parseResponse<DocumentStatus>(res);
}

export async function processDocument(id: string): Promise<DocumentDetail> {
  const res = await authenticatedFetch(`/documents/${id}/process`, {
    method: "POST",
  });
  return parseResponse<DocumentDetail>(res);
}

export async function reprocessDocument(
  id: string,
  options: { overwriteManual?: boolean } = {}
): Promise<DocumentDetail> {
  const query = options.overwriteManual ? "?overwrite_manual=true" : "";
  const res = await authenticatedFetch(`/documents/${id}/reprocess${query}`, {
    method: "POST",
  });
  return parseResponse<DocumentDetail>(res);
}

export async function updateDocumentReview(
  id: string,
  fields: DocumentReviewInput
): Promise<DocumentDetail> {
  const res = await authenticatedFetch(`/documents/${id}/review`, {
    method: "PATCH",
    body: JSON.stringify(fields),
  });
  return parseResponse<DocumentDetail>(res);
}

export async function confirmDocument(
  id: string,
  options?: {
    movement_type?: MovementType | null;
    category?: string | null;
    locale?: string;
  }
): Promise<DocumentDetail> {
  const res = await authenticatedFetch(`/documents/${id}/confirm`, {
    method: "POST",
    body: options ? JSON.stringify(options) : undefined,
  });
  return parseResponse<DocumentDetail>(res);
}

export async function getDocumentHistory(
  id: string
): Promise<DocumentHistoryResponse> {
  const res = await authenticatedFetch(`/documents/${id}/history`);
  return parseResponse<DocumentHistoryResponse>(res);
}

export async function getDocumentFileBlob(id: string): Promise<Blob> {
  const res = await authenticatedFetch(`/documents/${id}/file`);
  if (!res.ok) {
    const text = await res.text();
    let message = `Erro ${res.status} ao carregar arquivo`;
    let code = "HTTP_ERROR";
    try {
      const body = JSON.parse(text) as {
        error?: { code?: string; message?: string };
      };
      message = body.error?.message ?? message;
      code = body.error?.code ?? code;
    } catch {
      // mantém mensagem padrão
    }
    throw new FinanceApiError(message, res.status, code);
  }
  return res.blob();
}

function uploadOnce(
  file: File,
  onProgress?: (percent: number) => void
): Promise<DocumentDetail> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_PREFIX}/documents/upload`);
    xhr.withCredentials = true;
    const csrf = getCsrfToken();
    if (csrf) xhr.setRequestHeader("X-CSRF-Token", csrf);
    if (_activeWorkspaceId) {
      xhr.setRequestHeader("X-Workspace-ID", _activeWorkspaceId);
    }
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) {
        onProgress(Math.round((event.loaded / event.total) * 100));
      }
    };
    xhr.onerror = () => {
      reject(
        new FinanceApiError(
          "Falha de rede ao enviar o documento",
          0,
          "NETWORK_ERROR"
        )
      );
    };
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        body = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        if (onProgress) onProgress(100);
        resolve(body as DocumentDetail);
        return;
      }
      const errorBody = body as {
        error?: { code?: string; message?: string };
      } | null;
      reject(
        new FinanceApiError(
          errorBody?.error?.message ?? `Erro ${xhr.status} no upload`,
          xhr.status,
          errorBody?.error?.code ?? "UPLOAD_ERROR"
        )
      );
    };
    const formData = new FormData();
    formData.append("file", file, file.name);
    xhr.send(formData);
  });
}

export async function uploadDocument(
  file: File,
  onProgress?: (percent: number) => void
): Promise<DocumentDetail> {
  try {
    return await uploadOnce(file, onProgress);
  } catch (error) {
    if (error instanceof FinanceApiError && error.status === 401) {
      const refreshed = await rotateSession();
      if (refreshed) {
        return uploadOnce(file, onProgress);
      }
    }
    throw error;
  }
}

/* --------------------- Lançamentos financeiros / Excel --------------------- */

export type MovementType = "pix_received" | "pix_sent";

export interface FinancialEntry {
  id: string;
  document_id: string;
  receipt_id: string;
  user_id: string;
  export_id: string | null;
  movement_type: MovementType | string;
  movement_type_label: string;
  category: string | null;
  entry_date: string;
  entry_time: string | null;
  timezone: string | null;
  occurred_at: string | null;
  amount: string;
  payer_name: string;
  receiver_name: string;
  financial_institution: string;
  transaction_id: string;
  end_to_end_id: string | null;
  description: string | null;
  source_filename: string;
  source_sha256: string;
  export_status: "pending" | "exported" | "failed" | string;
  exported_at: string | null;
  export_error: string | null;
  locale: string;
  created_at: string;
  updated_at: string;
}

export interface FinancialSummary {
  total_entries: number;
  total_received_count: number;
  total_sent_count: number;
  total_received_amount: string;
  total_sent_amount: string;
  last_entry_at: string | null;
  last_export_at: string | null;
  has_excel_file: boolean;
}

export interface FinancialEntryListResponse {
  summary: FinancialSummary;
  entries: FinancialEntry[];
}

export interface ExportHistoryItem {
  id: string;
  format: string;
  status: string;
  filters: Record<string, unknown> | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface FinancialEntryFilters {
  dateFrom?: string;
  dateTo?: string;
  movementType?: string;
  institution?: string;
  status?: string;
}

export async function createFinancialEntryFromDocument(
  documentId: string,
  input: {
    movement_type?: MovementType | null;
    category?: string | null;
    locale?: string;
    allow_duplicate_transaction_id?: boolean;
  }
): Promise<FinancialEntry> {
  const res = await authenticatedFetch(`/entries/from-document/${documentId}`, {
    method: "POST",
    body: JSON.stringify(input),
  });
  return parseResponse<FinancialEntry>(res);
}

export async function listFinancialEntries(
  filters: FinancialEntryFilters = {}
): Promise<FinancialEntryListResponse> {
  const params = new URLSearchParams();
  if (filters.dateFrom) params.set("date_from", filters.dateFrom);
  if (filters.dateTo) params.set("date_to", filters.dateTo);
  if (filters.movementType) params.set("movement_type", filters.movementType);
  if (filters.institution) params.set("institution", filters.institution);
  if (filters.status) params.set("status", filters.status);
  const query = params.toString();
  const res = await authenticatedFetch(`/entries${query ? `?${query}` : ""}`);
  return parseResponse<FinancialEntryListResponse>(res);
}

export async function getFinancialEntry(entryId: string): Promise<FinancialEntry> {
  const res = await authenticatedFetch(`/entries/${entryId}`);
  return parseResponse<FinancialEntry>(res);
}

export async function listExportHistory(): Promise<ExportHistoryItem[]> {
  const res = await authenticatedFetch("/entries/exports/history");
  return parseResponse<ExportHistoryItem[]>(res);
}

export async function downloadUserExcelBlob(locale = "pt-BR"): Promise<Blob> {
  const params = new URLSearchParams({ locale });
  const res = await authenticatedFetch(`/entries/export/download?${params.toString()}`);
  if (!res.ok) {
    const text = await res.text();
    let message = `Erro ${res.status} ao baixar planilha Excel`;
    let code = "HTTP_ERROR";
    try {
      const body = JSON.parse(text) as {
        error?: { code?: string; message?: string };
      };
      message = body.error?.message ?? message;
      code = body.error?.code ?? code;
    } catch {
      // mantém mensagem padrão
    }
    throw new FinanceApiError(message, res.status, code);
  }
  return res.blob();
}

/* --------------------- Dívidas, Parcelas e Planilhas Mensais --------------------- */

export type DebtFrequency =
  | "weekly"
  | "biweekly"
  | "monthly"
  | "bimonthly"
  | "quarterly"
  | "semiannual"
  | "annual"
  | "custom";

export interface DebtInstallment {
  id: string;
  debt_id: string;
  debt_name: string;
  installment_number: number;
  total_installments: number;
  due_date: string;
  reference_year: number;
  reference_month: number;
  amount: string;
  status: "pending" | "paid" | "overdue" | "cancelled" | string;
  status_label: string;
  paid_date: string | null;
  paid_at: string | null;
  paid_amount: string | null;
  paid_by: string | null;
  was_overdue: boolean;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface DebtSummary {
  id: string;
  user_id: string;
  name: string;
  description: string | null;
  first_due_date: string;
  last_due_date: string | null;
  next_due_date: string | null;
  installment_amount: string;
  total_installments: number;
  total_amount: string;
  frequency: DebtFrequency | string;
  frequency_label: string;
  custom_interval_days: number | null;
  notes: string | null;
  status: "active" | "completed" | "cancelled" | string;
  paid_count: number;
  pending_count: number;
  overdue_count: number;
  cancelled_count: number;
  cancelled_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DebtDetail extends DebtSummary {
  installments: DebtInstallment[];
}

export interface DebtHistoryEvent {
  id: number;
  debt_id: string;
  installment_id: string | null;
  action: string;
  actor_user_id: string | null;
  actor_name: string | null;
  actor_email: string | null;
  before_data: Record<string, unknown> | null;
  after_data: Record<string, unknown> | null;
  created_at: string;
}

export interface MonthlySpreadsheetSummary {
  year: number;
  month: number;
  month_label: string;
  pix_count: number;
  pix_received_amount: string;
  pix_sent_amount: string;
  installments_total: number;
  installments_paid: number;
  installments_pending: number;
  installments_overdue: number;
  installments_cancelled: number;
  has_data: boolean;
  has_file: boolean;
  status: string;
  last_generated_at: string | null;
  error_message: string | null;
}

export async function createDebt(input: {
  name: string;
  description?: string | null;
  first_due_date: string;
  installment_amount: string;
  total_installments: number;
  frequency: DebtFrequency;
  custom_interval_days?: number | null;
  notes?: string | null;
  locale?: string;
}): Promise<DebtDetail> {
  const res = await authenticatedFetch("/debts", {
    method: "POST",
    body: JSON.stringify(input),
  });
  return parseResponse<DebtDetail>(res);
}

export async function listDebts(status?: string): Promise<DebtSummary[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  const res = await authenticatedFetch(`/debts${query}`);
  return parseResponse<DebtSummary[]>(res);
}

export async function getDebt(id: string): Promise<DebtDetail> {
  const res = await authenticatedFetch(`/debts/${id}`);
  return parseResponse<DebtDetail>(res);
}

export async function updateDebt(
  id: string,
  input: {
    name?: string;
    description?: string | null;
    installment_amount?: string;
    notes?: string | null;
    confirm_future_changes?: boolean;
    locale?: string;
  }
): Promise<DebtDetail> {
  const res = await authenticatedFetch(`/debts/${id}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
  return parseResponse<DebtDetail>(res);
}

export async function cancelDebt(id: string, locale = "pt-BR"): Promise<DebtDetail> {
  const res = await authenticatedFetch(
    `/debts/${id}/cancel?locale=${encodeURIComponent(locale)}`,
    { method: "POST" }
  );
  return parseResponse<DebtDetail>(res);
}

export async function getDebtHistory(id: string): Promise<DebtHistoryEvent[]> {
  const res = await authenticatedFetch(`/debts/${id}/history`);
  return parseResponse<DebtHistoryEvent[]>(res);
}

export async function markInstallmentPaid(
  installmentId: string,
  input: {
    paid_date?: string | null;
    paid_amount?: string | null;
    notes?: string | null;
    locale?: string;
  } = {}
): Promise<DebtInstallment> {
  const res = await authenticatedFetch(`/debts/installments/${installmentId}/pay`, {
    method: "POST",
    body: JSON.stringify(input),
  });
  return parseResponse<DebtInstallment>(res);
}

export async function listMonthlySpreadsheets(
  year?: number
): Promise<MonthlySpreadsheetSummary[]> {
  const query = year ? `?year=${year}` : "";
  const res = await authenticatedFetch(`/spreadsheets${query}`);
  return parseResponse<MonthlySpreadsheetSummary[]>(res);
}

export async function downloadMonthlySpreadsheetBlob(
  year: number,
  month: number,
  locale = "pt-BR"
): Promise<Blob> {
  const res = await authenticatedFetch(
    `/spreadsheets/${year}/${month}/download?locale=${encodeURIComponent(locale)}`
  );
  if (!res.ok) {
    const text = await res.text();
    let message = `Erro ${res.status} ao baixar planilha mensal`;
    let code = "HTTP_ERROR";
    try {
      const body = JSON.parse(text) as { error?: { code?: string; message?: string } };
      message = body.error?.message ?? message;
      code = body.error?.code ?? code;
    } catch {
      // mantém padrão
    }
    throw new FinanceApiError(message, res.status, code);
  }
  return res.blob();
}

export async function rebuildMonthlySpreadsheet(
  year: number,
  month: number,
  locale = "pt-BR"
): Promise<MonthlySpreadsheetSummary> {
  const res = await authenticatedFetch(
    `/spreadsheets/${year}/${month}/rebuild?locale=${encodeURIComponent(locale)}`,
    { method: "POST" }
  );
  return parseResponse<MonthlySpreadsheetSummary>(res);
}

/* --------------------- Dashboard & Preview de Planilhas --------------------- */

export const FINANCE_DATA_CHANGED_EVENT = "finance:data-changed";
const FINANCE_SYNC_CHANNEL = "finance-os-sync";

export function notifyFinanceDataChanged(): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(FINANCE_DATA_CHANGED_EVENT));
  try {
    const channel = new BroadcastChannel(FINANCE_SYNC_CHANNEL);
    channel.postMessage({ type: "changed", ts: Date.now() });
    channel.close();
  } catch {
    // BroadcastChannel indisponível
  }
}

export function subscribeFinanceDataChanged(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const onEvent = () => callback();
  const onVisibility = () => {
    if (document.visibilityState === "visible") callback();
  };
  window.addEventListener(FINANCE_DATA_CHANGED_EVENT, onEvent);
  window.addEventListener("focus", onEvent);
  document.addEventListener("visibilitychange", onVisibility);

  let channel: BroadcastChannel | null = null;
  try {
    channel = new BroadcastChannel(FINANCE_SYNC_CHANNEL);
    channel.onmessage = () => callback();
  } catch {
    channel = null;
  }

  return () => {
    window.removeEventListener(FINANCE_DATA_CHANGED_EVENT, onEvent);
    window.removeEventListener("focus", onEvent);
    document.removeEventListener("visibilitychange", onVisibility);
    if (channel) channel.close();
  };
}

export interface DashboardRecentEntry {
  id: string;
  document_id: string;
  entry_date: string;
  entry_time: string | null;
  movement_type: string;
  movement_type_label: string;
  amount: string;
  payer_name: string;
  receiver_name: string;
  financial_institution: string;
  transaction_id: string;
  source_filename: string;
  export_status: string;
}

export interface DashboardPendingDoc {
  id: string;
  original_filename: string;
  status: string;
  review_status: string | null;
  extracted_amount: string | null;
  created_at: string;
}

export interface DashboardSummary {
  year: number | null;
  month: number | null;
  period_label: string;
  total_received: string;
  total_spent: string;
  balance: string;
  total_entries: number;
  received_count: number;
  sent_count: number;
  pending_review_count: number;
  possible_duplicates_count: number;
  installments_pending_count: number;
  installments_overdue_count: number;
  available_years: number[];
  recent_entries: DashboardRecentEntry[];
  pending_documents: DashboardPendingDoc[];
}

export interface SpreadsheetPreviewEntry {
  id: string;
  document_id: string;
  payer_name: string;
  entry_date: string;
  entry_time: string | null;
  amount: string;
  receiver_name: string;
  paid: string;
  transaction_id: string;
  reference: string;
  movement_type: string;
  movement_type_label: string;
}

export interface SpreadsheetPreviewInstallment {
  id: string;
  debt_id: string;
  debt_name: string;
  installment_number: number;
  total_installments: number;
  due_date: string;
  amount: string;
  status: string;
  status_label: string;
  paid_date: string | null;
  notes: string | null;
}

export interface SpreadsheetPreviewResponse {
  year: number;
  month: number;
  total_received: string;
  total_spent: string;
  balance: string;
  entries: SpreadsheetPreviewEntry[];
  installments: SpreadsheetPreviewInstallment[];
}

export async function getDashboardSummary(
  params: { year?: number; month?: number } = {}
): Promise<DashboardSummary> {
  const qs = new URLSearchParams();
  if (params.year) qs.set("year", String(params.year));
  if (params.month) qs.set("month", String(params.month));
  const query = qs.toString();
  const res = await authenticatedFetch(
    `/dashboard/summary${query ? `?${query}` : ""}`
  );
  return parseResponse<DashboardSummary>(res);
}

export function getMyAvatarUrl(version = 0): string {
  return `${API_PREFIX}/auth/me/avatar?v=${version}`;
}

export async function updateMyProfile(payload: {
  name?: string;
  theme_preference?: ThemePreference;
}): Promise<FinanceUser> {
  const res = await authenticatedFetch("/auth/me", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
  return parseResponse<FinanceUser>(res);
}

export async function uploadMyAvatar(file: File): Promise<FinanceUser> {
  const form = new FormData();
  form.append("file", file);
  const res = await authenticatedFetch("/auth/me/avatar", {
    method: "POST",
    body: form,
  });
  return parseResponse<FinanceUser>(res);
}

export async function deleteMyAvatar(): Promise<FinanceUser> {
  const res = await authenticatedFetch("/auth/me/avatar", {
    method: "DELETE",
  });
  return parseResponse<FinanceUser>(res);
}

export async function previewMonthlySpreadsheet(
  year: number,
  month: number
): Promise<SpreadsheetPreviewResponse> {
  const res = await authenticatedFetch(`/spreadsheets/${year}/${month}/preview`);
  return parseResponse<SpreadsheetPreviewResponse>(res);
}

/* --------------------- Exclusão definitiva e Relatórios (Ordem 012) --------------------- */

export interface DeleteDocumentResult {
  deleted: boolean;
  document_id: string;
  removed_entry_ids: string[];
  file_removed: boolean;
  message: string;
}

export async function deleteDocumentPermanently(
  documentId: string
): Promise<DeleteDocumentResult> {
  const res = await authenticatedFetch(`/documents/${documentId}`, {
    method: "DELETE",
  });
  return parseResponse<DeleteDocumentResult>(res);
}

export interface ReportPie {
  positive_count: number;
  negative_count: number;
  total_count: number;
  positive_pct: number;
  negative_pct: number;
}

export interface ReportDocumentsSummary {
  total_documents: number;
  processed_count: number;
  pending_review_count: number;
  confirmed_count: number;
  failed_count: number;
  possible_duplicates_count: number;
}

export interface ReportDuplicateItem {
  document_id: string;
  original_filename: string;
  identified_at: string;
  amount: string | null;
  status: string;
  review_status: string;
  transaction_id: string | null;
  related_documents: Array<{
    document_id: string;
    original_filename: string;
  }>;
}

export interface ReportHistoryItem {
  id: string;
  document_id: string;
  entry_date: string;
  entry_time: string | null;
  payer_name: string;
  receiver_name: string;
  movement_type: string;
  movement_type_label: string;
  amount: string;
  transaction_id: string;
  financial_institution: string;
}

export interface ReportSummary {
  period_label: string;
  total_received: string;
  total_sent: string;
  balance: string;
  total_transactions: number;
  received_count: number;
  sent_count: number;
  pie: ReportPie;
  documents: ReportDocumentsSummary;
  possible_duplicates: ReportDuplicateItem[];
  history: ReportHistoryItem[];
  total_history: number;
  page: number;
  page_size: number;
  total_pages: number;
  available_years: number[];
}

export interface ReportFilters {
  dateFrom?: string;
  dateTo?: string;
  year?: number;
  month?: number;
  movementType?: string;
  page?: number;
  pageSize?: number;
}

function buildReportQuery(filters: ReportFilters): string {
  const qs = new URLSearchParams();
  if (filters.dateFrom) qs.set("date_from", filters.dateFrom);
  if (filters.dateTo) qs.set("date_to", filters.dateTo);
  if (filters.year) qs.set("year", String(filters.year));
  if (filters.month) qs.set("month", String(filters.month));
  if (filters.movementType) qs.set("movement_type", filters.movementType);
  if (filters.page) qs.set("page", String(filters.page));
  if (filters.pageSize) qs.set("page_size", String(filters.pageSize));
  const str = qs.toString();
  return str ? `?${str}` : "";
}

export async function getReportsSummary(
  filters: ReportFilters = {}
): Promise<ReportSummary> {
  const res = await authenticatedFetch(`/reports/summary${buildReportQuery(filters)}`);
  return parseResponse<ReportSummary>(res);
}

export async function downloadReportBlob(
  format: "csv" | "xlsx",
  filters: ReportFilters = {}
): Promise<Blob> {
  const res = await authenticatedFetch(
    `/reports/export/${format}${buildReportQuery(filters)}`
  );
  if (!res.ok) {
    let message = `Falha ao exportar relatório (${res.status})`;
    try {
      const data = await res.json();
      if (data?.error?.message) message = data.error.message;
    } catch {
      // ignora
    }
    throw new FinanceApiError(message, res.status, "REPORT_EXPORT_ERROR");
  }
  return res.blob();
}

/* ------------------ Workspaces, Grupos, Convites e Auditoria ------------------ */

export type WorkspaceType = "personal" | "business";
export type WorkspaceRole = "owner" | "member";

export interface FinancialAccessStatus {
  allowed: boolean;
  enforced: boolean;
  reason?: string | null;
  next_allowed_at?: string | null;
  next_allowed_label?: string | null;
}

export interface WorkspaceItem {
  id: string;
  name: string;
  type: WorkspaceType;
  owner_user_id: string;
  role: WorkspaceRole;
  member_count: number;
  is_active_workspace: boolean;
  settings: Record<string, unknown>;
  financial_access?: FinancialAccessStatus;
  created_at: string;
}

export interface WorkspaceMemberItem {
  id: string;
  workspace_id: string;
  user_id: string;
  name: string;
  email: string;
  role: WorkspaceRole;
  joined_at: string;
}

export interface WorkspaceInvitationItem {
  id: string;
  workspace_id: string;
  invite_type: "email" | "code";
  invited_email: string | null;
  code_hint: string | null;
  status: "pending" | "accepted" | "expired" | "revoked" | "exhausted";
  max_uses: number;
  use_count: number;
  expires_at: string;
  accepted_at: string | null;
  revoked_at: string | null;
  created_at: string;
  created_by_name: string | null;
  invite_code?: string | null;
  invite_link?: string | null;
  email_sent?: boolean;
}

export interface WorkspaceAuditItem {
  id: number;
  workspace_id: string | null;
  actor_user_id: string | null;
  actor_name: string | null;
  actor_email: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  entity_reference?: string | null;
  result: string;
  metadata: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

export async function listWorkspaces(): Promise<WorkspaceItem[]> {
  const res = await authenticatedFetch("/workspaces");
  return parseResponse<WorkspaceItem[]>(res);
}

export async function createWorkspace(name: string): Promise<WorkspaceItem> {
  const res = await authenticatedFetch("/workspaces", {
    method: "POST",
    body: JSON.stringify({ name }),
  });
  return parseResponse<WorkspaceItem>(res);
}

export async function switchWorkspaceApi(workspaceId: string): Promise<WorkspaceItem> {
  const res = await authenticatedFetch("/workspaces/switch", {
    method: "POST",
    body: JSON.stringify({ workspace_id: workspaceId }),
  });
  return parseResponse<WorkspaceItem>(res);
}

export async function updateCurrentWorkspace(payload: {
  name?: string;
  settings?: Record<string, unknown>;
}): Promise<WorkspaceItem> {
  const res = await authenticatedFetch("/workspaces/current", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
  return parseResponse<WorkspaceItem>(res);
}

export async function listWorkspaceMembers(): Promise<WorkspaceMemberItem[]> {
  const res = await authenticatedFetch("/workspaces/current/members");
  return parseResponse<WorkspaceMemberItem[]>(res);
}

export async function removeWorkspaceMember(targetUserId: string): Promise<void> {
  const res = await authenticatedFetch(`/workspaces/current/members/${targetUserId}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    await parseResponse<unknown>(res);
  }
}

export async function transferWorkspaceOwnership(
  newOwnerUserId: string
): Promise<WorkspaceItem> {
  const res = await authenticatedFetch("/workspaces/current/transfer-ownership", {
    method: "POST",
    body: JSON.stringify({ new_owner_user_id: newOwnerUserId }),
  });
  return parseResponse<WorkspaceItem>(res);
}

export async function leaveCurrentWorkspace(): Promise<{
  workspace: WorkspaceItem;
  message: string;
}> {
  const res = await authenticatedFetch("/workspaces/current/leave", {
    method: "POST",
  });
  return parseResponse<{ workspace: WorkspaceItem; message: string }>(res);
}

export async function inviteWorkspaceMemberByEmail(
  email: string,
  expiresHours = 72
): Promise<WorkspaceInvitationItem> {
  const res = await authenticatedFetch("/workspaces/current/invitations/email", {
    method: "POST",
    body: JSON.stringify({ email, expires_hours: expiresHours }),
  });
  return parseResponse<WorkspaceInvitationItem>(res);
}

export async function createWorkspaceInviteCode(
  maxUses = 10,
  expiresMinutes = 15
): Promise<WorkspaceInvitationItem> {
  const res = await authenticatedFetch("/workspaces/current/invitations/code", {
    method: "POST",
    body: JSON.stringify({ max_uses: maxUses, expires_minutes: expiresMinutes }),
  });
  return parseResponse<WorkspaceInvitationItem>(res);
}

export async function listWorkspaceInvitations(): Promise<WorkspaceInvitationItem[]> {
  const res = await authenticatedFetch("/workspaces/current/invitations");
  return parseResponse<WorkspaceInvitationItem[]>(res);
}

export async function revokeWorkspaceInvitation(
  invitationId: string
): Promise<WorkspaceInvitationItem> {
  const res = await authenticatedFetch(
    `/workspaces/current/invitations/${invitationId}/revoke`,
    { method: "POST" }
  );
  return parseResponse<WorkspaceInvitationItem>(res);
}

export async function acceptWorkspaceInvitation(
  tokenOrCode: string
): Promise<{ workspace: WorkspaceItem; message: string }> {
  const res = await authenticatedFetch("/workspaces/invitations/accept", {
    method: "POST",
    body: JSON.stringify({ token_or_code: tokenOrCode }),
  });
  return parseResponse<{ workspace: WorkspaceItem; message: string }>(res);
}

export async function listWorkspaceAudit(filters: {
  actorUserId?: string;
  action?: string;
  entityType?: string;
  limit?: number;
} = {}): Promise<WorkspaceAuditItem[]> {
  const params = new URLSearchParams();
  if (filters.actorUserId) params.set("actor_user_id", filters.actorUserId);
  if (filters.action) params.set("action", filters.action);
  if (filters.entityType) params.set("entity_type", filters.entityType);
  if (filters.limit) params.set("limit", String(filters.limit));
  const qs = params.toString();
  const res = await authenticatedFetch(`/workspaces/current/audit${qs ? `?${qs}` : ""}`);
  return parseResponse<WorkspaceAuditItem[]>(res);
}
