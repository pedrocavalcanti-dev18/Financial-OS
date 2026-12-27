/**
 * Rotas de ordens do proprietário — disparam o orquestrador multiagente.
 */

import { type Request, type Response, Router } from "express";
import { z } from "zod";
import { createApiResponse } from "@ai-company-os/shared";
import { validateBody } from "../middleware/validate.js";
import { asyncHandler } from "../middleware/asyncHandler.js";
import { createAuthMiddleware, getAuthUser } from "../middleware/auth.js";
import { HttpError } from "../errors.js";
import type { AppContainer } from "../services/container.js";
import { recordAudit } from "./helpers.js";

const orderSchema = z.object({
  request: z.string().trim().min(5, "Solicitação muito curta").max(4000),
  idempotencyKey: z.string().trim().min(1).max(160).optional(),
  priority: z.enum(["low", "medium", "high", "critical"]).optional(),
  allowedManagers: z.array(z.string().trim().min(1)).max(4).optional(),
});

export function createOrdersRouter(container: AppContainer): Router {
  const router = Router();
  const { authenticate, authorize } = createAuthMiddleware(container.auth);

  router.use(authenticate, authorize("admin"));

  router.post(
    "/",
    validateBody(orderSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const body = req.body as z.infer<typeof orderSchema>;
      const actor = getAuthUser(res)?.email ?? "owner";
      await recordAudit(container, res, "order.requested", "order", null, {
        idempotencyKey: body.idempotencyKey ?? null,
      });
      const result = await container.orchestrator.runOrder({
        request: body.request,
        requestedBy: actor,
        idempotencyKey: body.idempotencyKey,
        priority: body.priority,
        allowedManagers: body.allowedManagers,
      });
      if (!result.ok) {
        await recordAudit(container, res, "order.failed", "order", null, {
          error: result.error.message,
        });
        throw new HttpError(422, "ORDER_FAILED", result.error.message);
      }
      await recordAudit(
        container,
        res,
        "order.completed",
        "order",
        result.value.orderId,
        { verdict: result.value.verdict, taskCount: result.value.tasks.length }
      );
      res.json(createApiResponse(result.value));
    })
  );

  return router;
}
