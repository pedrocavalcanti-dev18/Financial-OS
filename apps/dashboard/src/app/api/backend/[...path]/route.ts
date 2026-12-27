import { isIP } from "node:net";
import type { NextRequest } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const maxDuration = 60;

const PROXY_PREFIX = "/api/backend";
const BACKEND_API_PREFIX = "/api/v1";
const DEFAULT_MAX_BODY_BYTES = 12 * 1024 * 1024;

const UUID = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}";

interface AllowedRule {
  pattern: RegExp;
  methods: readonly string[];
}

const ROUTES: readonly AllowedRule[] = [
  { pattern: /^\/health$/, methods: ["GET"] },
  { pattern: /^\/system\/status$/, methods: ["GET"] },
  {
    pattern:
      /^\/auth\/(?:login|logout|refresh|register|verify-email|resend-verification|forgot-password|reset-password|change-password)$/,
    methods: ["POST"],
  },
  { pattern: /^\/auth\/me$/, methods: ["GET", "PATCH"] },
  { pattern: /^\/auth\/me\/avatar$/, methods: ["GET", "POST", "DELETE"] },
  { pattern: /^\/users$/, methods: ["GET", "POST"] },
  { pattern: new RegExp(`^/users/${UUID}$`), methods: ["GET"] },
  { pattern: new RegExp(`^/users/${UUID}/role$`), methods: ["PATCH"] },
  {
    pattern: new RegExp(
      `^/users/${UUID}/(?:block|unblock|revoke-sessions)$`
    ),
    methods: ["POST"],
  },
  { pattern: new RegExp(`^/users/${UUID}/history$`), methods: ["GET"] },
  { pattern: /^\/documents$/, methods: ["GET"] },
  { pattern: /^\/documents\/upload$/, methods: ["POST"] },
  { pattern: new RegExp(`^/documents/${UUID}$`), methods: ["GET", "DELETE"] },
  {
    pattern: new RegExp(`^/documents/${UUID}/(?:status|file|history)$`),
    methods: ["GET"],
  },
  {
    pattern: new RegExp(`^/documents/${UUID}/review$`),
    methods: ["PATCH"],
  },
  {
    pattern: new RegExp(`^/documents/${UUID}/(?:process|reprocess|confirm)$`),
    methods: ["POST"],
  },
  { pattern: /^\/entries$/, methods: ["GET"] },
  { pattern: /^\/entries\/exports\/history$/, methods: ["GET"] },
  { pattern: /^\/entries\/export\/download$/, methods: ["GET"] },
  { pattern: new RegExp(`^/entries/${UUID}$`), methods: ["GET", "PATCH", "DELETE"] },
  {
    pattern: new RegExp(`^/entries/from-document/${UUID}$`),
    methods: ["POST"],
  },
  { pattern: /^\/workspaces$/, methods: ["GET", "POST"] },
  { pattern: /^\/workspaces\/switch$/, methods: ["POST"] },
  { pattern: /^\/workspaces\/invitations\/accept$/, methods: ["POST"] },
  { pattern: /^\/workspaces\/current$/, methods: ["GET", "PATCH"] },
  { pattern: /^\/workspaces\/current\/members$/, methods: ["GET"] },
  { pattern: new RegExp(`^/workspaces/current/members/${UUID}$`), methods: ["DELETE"] },
  { pattern: /^\/workspaces\/current\/leave$/, methods: ["POST"] },
  { pattern: /^\/workspaces\/current\/transfer-ownership$/, methods: ["POST"] },
  { pattern: /^\/workspaces\/current\/invitations$/, methods: ["GET"] },
  { pattern: /^\/workspaces\/current\/invitations\/(?:email|code)$/, methods: ["POST"] },
  {
    pattern: new RegExp(`^/workspaces/current/invitations/${UUID}/revoke$`),
    methods: ["POST"],
  },
  { pattern: /^\/workspaces\/current\/audit$/, methods: ["GET"] },
  { pattern: /^\/debts$/, methods: ["GET", "POST"] },
  { pattern: /^\/debts\/installments$/, methods: ["GET"] },
  { pattern: /^\/debts\/sync-overdue$/, methods: ["POST"] },
  {
    pattern: new RegExp(`^/debts/installments/${UUID}/pay$`),
    methods: ["POST"],
  },
  { pattern: new RegExp(`^/debts/${UUID}$`), methods: ["GET", "PATCH"] },
  { pattern: new RegExp(`^/debts/${UUID}/cancel$`), methods: ["POST"] },
  { pattern: new RegExp(`^/debts/${UUID}/history$`), methods: ["GET"] },
  { pattern: /^\/spreadsheets$/, methods: ["GET"] },
  {
    pattern: /^\/spreadsheets\/\d{4}\/\d{1,2}\/preview$/,
    methods: ["GET"],
  },
  {
    pattern: /^\/spreadsheets\/\d{4}\/\d{1,2}\/download$/,
    methods: ["GET"],
  },
  {
    pattern: /^\/spreadsheets\/\d{4}\/\d{1,2}\/rebuild$/,
    methods: ["POST"],
  },
  { pattern: /^\/dashboard\/summary$/, methods: ["GET"] },
  { pattern: /^\/reports\/summary$/, methods: ["GET"] },
  { pattern: /^\/reports\/export\/(?:csv|xlsx)$/, methods: ["GET"] },
];

const FORWARDED_REQUEST_HEADERS = [
  "accept",
  "accept-language",
  "authorization",
  "content-type",
  "cookie",
  "user-agent",
  "x-csrf-token",
  "x-request-id",
  "x-workspace-id",
] as const;

const FORWARDED_RESPONSE_HEADERS = [
  "cache-control",
  "content-disposition",
  "content-type",
  "content-security-policy",
  "etag",
  "last-modified",
  "referrer-policy",
  "retry-after",
  "x-content-type-options",
  "x-frame-options",
  "x-ratelimit-limit",
  "x-ratelimit-remaining",
  "x-request-id",
] as const;

function jsonError(status: number, code: string, message: string): Response {
  return new Response(
    JSON.stringify({ error: { code, message, details: null } }),
    {
      status,
      headers: {
        "content-type": "application/json; charset=utf-8",
        "cache-control": "no-store",
        "x-content-type-options": "nosniff",
      },
    }
  );
}

function getBackendOrigin(): string {
  const raw = (
    process.env.FINANCE_API_INTERNAL_URL ?? "http://127.0.0.1:8000"
  ).trim();
  const url = new URL(raw);
  if (url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error("INVALID_BACKEND_PROTOCOL");
  }
  if (url.username || url.password) {
    throw new Error("INVALID_BACKEND_CREDENTIALS");
  }
  const host = url.hostname.toLowerCase();
  const isLoopback = ["127.0.0.1", "localhost", "::1", "[::1]"].includes(host);
  // Para hosts remotos (ex.: Render), exigir HTTPS para evitar downgrade em nuvem.
  if (!isLoopback && url.protocol !== "https:") {
    throw new Error("INVALID_BACKEND_HOST");
  }
  if (url.pathname !== "/" && url.pathname !== "") {
    throw new Error("INVALID_BACKEND_PATH");
  }
  return url.origin;
}

function normalizePath(parts: string[] | undefined): string | null {
  if (!parts || parts.length === 0 || parts.length > 12) return null;
  const clean: string[] = [];
  for (const part of parts) {
    if (
      !part ||
      part.length > 80 ||
      part === "." ||
      part === ".." ||
      part.includes("/") ||
      part.includes("\\") ||
      part.includes("\0") ||
      part.includes("%")
    ) {
      return null;
    }
    if (!/^[A-Za-z0-9._-]+$/.test(part)) return null;
    clean.push(part);
  }
  return `/${clean.join("/")}`;
}

function getMaxBodyBytes(): number {
  const configured = Number(process.env.FINANCE_PROXY_MAX_BODY_BYTES);
  if (
    Number.isFinite(configured) &&
    configured >= 1024 &&
    configured <= 25 * 1024 * 1024
  ) {
    return Math.floor(configured);
  }
  return DEFAULT_MAX_BODY_BYTES;
}

function isTrustedIp(value: string | null): value is string {
  return typeof value === "string" && isIP(value.trim()) !== 0;
}

function getForwardedClientIp(request: NextRequest): string {
  const cfIp = request.headers.get("cf-connecting-ip");
  if (isTrustedIp(cfIp)) return cfIp.trim();
  const vercelIp = request.headers.get("x-vercel-forwarded-for");
  if (vercelIp) {
    const first = vercelIp.split(",")[0]?.trim() ?? null;
    if (isTrustedIp(first)) return first;
  }
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) {
    const first = forwarded.split(",")[0]?.trim() ?? null;
    if (isTrustedIp(first)) return first;
  }
  // Acesso local direto ao Next: identificador loopback.
  return "127.0.0.1";
}

function getForwardedProto(request: NextRequest): "http" | "https" {
  const cfVisitor = request.headers.get("cf-visitor");
  if (cfVisitor) {
    try {
      const parsed = JSON.parse(cfVisitor) as { scheme?: string };
      const scheme = parsed.scheme?.toLowerCase();
      if (scheme === "http" || scheme === "https") return scheme;
    } catch {
      // header inválido: ignora
    }
  }
  const forwardedProto = request.headers.get("x-forwarded-proto");
  if (forwardedProto) {
    const first = forwardedProto.split(",")[0]?.trim().toLowerCase();
    if (first === "http" || first === "https") return first;
  }
  if (request.headers.get("cf-connecting-ip")) return "https";
  return request.nextUrl.protocol === "https:" ? "https" : "http";
}

function rewriteSetCookie(cookie: string): string {
  // O backend emite Path=/api/v1/auth; no browser same-origin o refresh passa
  // a viver em /api/backend/auth. HttpOnly/Secure/SameSite são preservados.
  return cookie.replace(
    /(;\s*Path=)\/api\/v1(?=\/|;|$)/gi,
    `$1${PROXY_PREFIX}`
  );
}

function getSetCookies(headers: Headers): string[] {
  const maybe = headers as Headers & { getSetCookie?: () => string[] };
  if (typeof maybe.getSetCookie === "function") {
    return maybe.getSetCookie();
  }
  const single = headers.get("set-cookie");
  return single ? [single] : [];
}

async function handleProxy(
  request: NextRequest,
  context: { params: Promise<{ path?: string[] }> }
): Promise<Response> {
  const method = request.method.toUpperCase();
  const { path: rawParts } = await context.params;
  const pathname = normalizePath(rawParts);
  if (!pathname) {
    return jsonError(404, "PROXY_PATH_NOT_ALLOWED", "Rota não permitida");
  }
  const rule = ROUTES.find((item) => item.pattern.test(pathname));
  if (!rule) {
    return jsonError(404, "PROXY_PATH_NOT_ALLOWED", "Rota não permitida");
  }
  if (method === "OPTIONS") {
    return new Response(null, {
      status: 204,
      headers: {
        allow: rule.methods.join(", "),
        "cache-control": "no-store",
      },
    });
  }
  if (!rule.methods.includes(method)) {
    const response = jsonError(
      405,
      "PROXY_METHOD_NOT_ALLOWED",
      "Método não permitido para esta rota"
    );
    response.headers.set("allow", rule.methods.join(", "));
    return response;
  }

  let origin: string;
  try {
    origin = getBackendOrigin();
  } catch {
    return jsonError(
      502,
      "BACKEND_CONFIG_INVALID",
      "API financeira indisponível"
    );
  }

  const search = request.nextUrl.search;
  if (search.length > 2000) {
    return jsonError(400, "PROXY_QUERY_TOO_LONG", "Parâmetros inválidos");
  }

  const maxBody = getMaxBodyBytes();
  const declaredLength = Number(request.headers.get("content-length") ?? "0");
  if (Number.isFinite(declaredLength) && declaredLength > maxBody) {
    return jsonError(413, "PROXY_BODY_TOO_LARGE", "Requisição muito grande");
  }
  let body: ArrayBuffer | undefined;
  if (method !== "GET" && method !== "HEAD") {
    try {
      body = await request.arrayBuffer();
    } catch {
      return jsonError(400, "PROXY_BODY_INVALID", "Corpo inválido");
    }
    if (body.byteLength > maxBody) {
      return jsonError(413, "PROXY_BODY_TOO_LARGE", "Requisição muito grande");
    }
  }

  const headers = new Headers();
  for (const name of FORWARDED_REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  const clientIp = getForwardedClientIp(request);
  headers.set("x-forwarded-for", clientIp);
  headers.set("x-finance-client-ip", clientIp);
  headers.set("x-forwarded-proto", getForwardedProto(request));
  const proxySecret = (process.env.FINANCE_PROXY_SHARED_SECRET ?? "").trim();
  if (proxySecret) {
    headers.set("x-internal-proxy-secret", proxySecret);
  }

  const target = `${origin}${BACKEND_API_PREFIX}${pathname}${search}`;
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body,
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return jsonError(
      502,
      "BACKEND_UNAVAILABLE",
      "API financeira indisponível"
    );
  }
  if (upstream.status >= 300 && upstream.status < 400) {
    return jsonError(
      502,
      "BACKEND_REDIRECT_BLOCKED",
      "Resposta inválida da API financeira"
    );
  }

  const responseHeaders = new Headers();
  for (const name of FORWARDED_RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value !== null) responseHeaders.set(name, value);
  }
  if (!responseHeaders.has("cache-control")) {
    responseHeaders.set("cache-control", "no-store");
  }
  if (!responseHeaders.has("x-content-type-options")) {
    responseHeaders.set("x-content-type-options", "nosniff");
  }
  for (const cookie of getSetCookies(upstream.headers)) {
    responseHeaders.append("set-cookie", rewriteSetCookie(cookie));
  }

  const noBody =
    method === "HEAD" || upstream.status === 204 || upstream.status === 304;
  return new Response(noBody ? null : upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export {
  handleProxy as GET,
  handleProxy as POST,
  handleProxy as PUT,
  handleProxy as PATCH,
  handleProxy as DELETE,
  handleProxy as HEAD,
  handleProxy as OPTIONS,
};
