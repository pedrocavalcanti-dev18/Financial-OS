/**
 * Rota de auditoria (admin apenas).
 */

import { type Request, type Response, Router } from "express";
import { createApiResponse } from "@ai-company-os/shared";
import { asyncHandler } from "../middleware/asyncHandler.js";
import { createAuthMiddleware } from "../middleware/auth.js";
import type { AppContainer } from "../services/container.js";

export function createAuditRouter(container: AppContainer): Router {
  const router = Router();
  const { authenticate, authorize } = createAuthMiddleware(container.auth);

  router.use(authenticate, authorize("admin"));

  router.get(
    "/",
    asyncHandler(async (req: Request, res: Response) => {
      const limitRaw = Number(req.query.limit ?? 100);
      const limit = Number.isFinite(limitRaw)
        ? Math.max(1, Math.min(limitRaw, 500))
        : 100;
      res.json(createApiResponse(await container.audit.list(limit)));
    })
  );

  return router;
}
