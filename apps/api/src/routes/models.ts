/**
 * Rotas de roteamento de modelos (JWT obrigatório; escrita restrita a
 * admin/operator).
 */

import { type Request, type Response, Router } from "express";
import { z } from "zod";
import { createApiResponse } from "@ai-company-os/shared";
import { validateBody } from "../middleware/validate.js";
import { asyncHandler } from "../middleware/asyncHandler.js";
import { createAuthMiddleware } from "../middleware/auth.js";
import { HttpError } from "../errors.js";
import type { AppContainer } from "../services/container.js";
import { recordAudit } from "./helpers.js";

const registerRouteSchema = z.object({
  provider: z.enum(["opencode", "openai", "anthropic"]),
  model: z.string().trim().min(1, "model é obrigatório"),
  agentId: z.string().trim().min(1, "agentId é obrigatório"),
  department: z.string().trim().min(1).optional(),
  priority: z.coerce.number().int().min(1).optional(),
});

type RegisterRouteBody = z.infer<typeof registerRouteSchema>;

export function createModelsRouter(container: AppContainer): Router {
  const router = Router();
  const { authenticate, authorize } = createAuthMiddleware(container.auth);
  const canWrite = authorize("admin", "operator");

  router.use(authenticate);

  router.get(
    "/routes",
    asyncHandler(async (_req: Request, res: Response) => {
      res.json(
        createApiResponse(await container.modelRouter.listModelRoutes())
      );
    })
  );

  router.post(
    "/routes",
    canWrite,
    validateBody(registerRouteSchema),
    asyncHandler(async (req: Request, res: Response) => {
      try {
        const route = await container.modelRouter.registerRoute(
          req.body as RegisterRouteBody
        );
        await recordAudit(
          container,
          res,
          "model_route.create",
          "model_route",
          route.id,
          { provider: route.provider, model: route.model, agentId: route.agentId }
        );
        res.status(201).json(createApiResponse(route));
      } catch (caught) {
        const message = caught instanceof Error ? caught.message : String(caught);
        throw new HttpError(400, "MODEL_ROUTE_CREATE_ERROR", message);
      }
    })
  );

  router.delete(
    "/routes/:id",
    canWrite,
    asyncHandler(async (req: Request, res: Response) => {
      const removed = await container.modelRouter.removeRoute(req.params.id);
      if (!removed) {
        throw new HttpError(
          404,
          "MODEL_ROUTE_NOT_FOUND",
          `Rota não encontrada: ${req.params.id}`
        );
      }
      await recordAudit(
        container,
        res,
        "model_route.delete",
        "model_route",
        req.params.id
      );
      res.json(createApiResponse({ removed: true }));
    })
  );

  return router;
}
