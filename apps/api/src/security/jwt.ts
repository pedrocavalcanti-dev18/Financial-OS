/**
 * JWT HS256 implementado com node:crypto (sem dependências externas).
 */

import { createHmac, timingSafeEqual } from "node:crypto";

export type UserRole = "admin" | "operator" | "viewer";

export const USER_ROLES: readonly UserRole[] = [
  "admin",
  "operator",
  "viewer",
] as const;

export interface JwtPayload {
  sub: string;
  email: string;
  role: UserRole;
  iat: number;
  exp: number;
}

function base64UrlEncode(input: Buffer | string): string {
  return Buffer.from(input).toString("base64url");
}

function base64UrlDecode(input: string): Buffer {
  return Buffer.from(input, "base64url");
}

function sign(data: string, secret: string): string {
  return createHmac("sha256", secret).update(data).digest("base64url");
}

/** Converte "7d", "12h", "30m" ou "3600s" em segundos. */
export function parseDurationSeconds(input: string): number {
  const match = /^(\d+)(s|m|h|d)$/.exec(input.trim());
  if (!match) {
    throw new Error(
      `JWT_EXPIRES_IN inválido: "${input}". Use formato <n>(s|m|h|d), ex.: 7d`
    );
  }
  const value = Number(match[1]);
  const unit = match[2];
  const factor = unit === "s" ? 1 : unit === "m" ? 60 : unit === "h" ? 3600 : 86400;
  return value * factor;
}

export function signJwt(
  input: { sub: string; email: string; role: UserRole },
  secret: string,
  expiresIn = "7d"
): { token: string; expiresAt: string; expiresInSeconds: number } {
  const now = Math.floor(Date.now() / 1000);
  const expiresInSeconds = parseDurationSeconds(expiresIn);
  const exp = now + expiresInSeconds;

  const header = base64UrlEncode(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const payload: JwtPayload = {
    sub: input.sub,
    email: input.email,
    role: input.role,
    iat: now,
    exp,
  };
  const body = base64UrlEncode(JSON.stringify(payload));
  const data = `${header}.${body}`;
  const signature = sign(data, secret);

  return {
    token: `${data}.${signature}`,
    expiresAt: new Date(exp * 1000).toISOString(),
    expiresInSeconds,
  };
}

export function verifyJwt(token: string, secret: string): JwtPayload | null {
  try {
    const parts = token.split(".");
    if (parts.length !== 3) return null;
    const [header, body, signature] = parts;
    if (!header || !body || !signature) return null;

    const expected = sign(`${header}.${body}`, secret);
    const a = Buffer.from(signature);
    const b = Buffer.from(expected);
    if (a.length !== b.length || !timingSafeEqual(a, b)) return null;

    const parsedHeader = JSON.parse(base64UrlDecode(header).toString("utf8")) as {
      alg?: unknown;
    };
    if (parsedHeader.alg !== "HS256") return null;

    const payload = JSON.parse(
      base64UrlDecode(body).toString("utf8")
    ) as Partial<JwtPayload>;
    if (
      typeof payload.sub !== "string" ||
      typeof payload.email !== "string" ||
      typeof payload.role !== "string" ||
      !USER_ROLES.includes(payload.role as UserRole) ||
      typeof payload.iat !== "number" ||
      typeof payload.exp !== "number"
    ) {
      return null;
    }

    const now = Math.floor(Date.now() / 1000);
    if (payload.exp <= now) return null;

    return payload as JwtPayload;
  } catch {
    return null;
  }
}
