/**
 * Rotas de approvals (autorização do proprietário para ações VERMELHAS).
 */

import { type Request, type Response, Router } from "express";
import { z } from "zod";
import { createApiResponse } from "@ai-company-os/shared";
import { validateBody } from "../middleware/validate.js";
import { asyncHandler } from "../middleware/asyncHandler.js";
import { createAuthMiddleware, getAuthUser } from "../middleware/auth.js";
import { HttpError } from "../errors.js";
import { classifyAction } from "../security/policy.js";
import type { AppContainer } from "../services/container.js";
import { recordAudit } from "./helpers.js";

const createSchema = z.object({
  action: z.string().trim().min(1).max(160),
  reason: z.string().trim().min(1).max(2000),
  taskId: z.string().trim().min(1).nullable().optional(),
  resourceId: z.string().trim().min(1).nullable().optional(),
});

const decideSchema = z.object({
  decision: z.enum(["approved", "rejected"]),
  note: z.string().max(2000).optional(),
});

export function createApprovalsRouter(container: AppContainer): Router {
  const router = Router();
  const { authenticate, authorize } = createAuthMiddleware(container.auth);
  const canRequest = authorize("admin", "operator");
  const ownerOnly = authorize("admin");

  router.use(authenticate);

  router.get(
    "/",
    canRequest,
    asyncHandler(async (_req: Request, res: Response) => {
      const approvals = await container.approvals.list(100);
      res.json(createApiResponse(approvals));
    })
  );

  router.post(
    "/",
    canRequest,
    validateBody(createSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const body = req.body as z.infer<typeof createSchema>;
      const classification = classifyAction(body.action);
      if (classification.level === "GREEN") {
        throw new HttpError(
          400,
          "APPROVAL_NOT_REQUIRED",
          `Ação "${body.action}" é classificada como VERDE e não requer aprovação`
        );
      }
      const actor = getAuthUser(res)?.email ?? "system";
      const approval = await container.approvals.create({
        action: body.action,
        reason: body.reason,
        taskId: body.taskId ?? null,
        resourceId: body.resourceId ?? null,
        requestedBy: actor,
      });
      await recordAudit(
        container,
        res,
        "approval.requested",
        "approval",
        approval.id,
        { action: body.action, level: classification.level }
      );
      res.status(201).json(createApiResponse(approval));
    })
  );

  router.post(
    "/:id/decide",
    ownerOnly,
    validateBody(decideSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const existing = await container.approvals.get(req.params.id);
      if (!existing) {
        throw new HttpError(
          404,
          "APPROVAL_NOT_FOUND",
          `Approval não encontrado: ${req.params.id}`
        );
      }
      if (existing.status !== "pending") {
        throw new HttpError(
          409,
          "APPROVAL_ALREADY_DECIDED",
          `Approval já decidido: ${existing.status}`
        );
      }
      const body = req.body as z.infer<typeof decideSchema>;
      const actor = getAuthUser(res)?.email ?? "owner";
      const updated = await container.approvals.decide(req.params.id, {
        status: body.decision,
        decidedBy: actor,
        decisionNote: body.note,
      });
      if (!updated) {
        throw new HttpError(
          409,
          "APPROVAL_DECIDE_CONFLICT",
          "Não foi possível decidir o approval"
        );
      }
      await recordAudit(
        container,
        res,
        `approval.${body.decision}`,
        "approval",
        updated.id,
        { action: updated.action }
      );
      res.json(createApiResponse(updated));
    })
  );

  return router;
}
