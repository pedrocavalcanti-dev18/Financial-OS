/**
 * Helpers comuns das rotas: auditoria e mapeamento de mensagens de erro.
 */

import type { Response } from "express";
import { getAuthUser } from "../middleware/auth.js";
import type { AppContainer } from "../services/container.js";

export async function recordAudit(
  container: AppContainer,
  res: Response,
  action: string,
  resourceType: string,
  resourceId: string | null,
  metadata?: Record<string, unknown>
): Promise<void> {
  const user = getAuthUser(res);
  await container.audit.record({
    actor: user?.email ?? "system",
    action,
    resourceType,
    resourceId,
    ...(metadata ? { metadata } : {}),
  });
}

export function statusFromMessage(message: string, fallback = 400): number {
  return /não encontrad/i.test(message) ? 404 : fallback;
}
