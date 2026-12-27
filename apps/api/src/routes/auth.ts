/**
 * Rotas de autenticação e usuários (JWT + scrypt).
 */

import { type Request, type Response, Router } from "express";
import { z } from "zod";
import { createApiResponse } from "@ai-company-os/shared";
import { validateBody } from "../middleware/validate.js";
import { asyncHandler } from "../middleware/asyncHandler.js";
import { createAuthMiddleware } from "../middleware/auth.js";
import { HttpError } from "../errors.js";
import type { AppContainer } from "../services/container.js";

const registerSchema = z.object({
  email: z.string().email("E-mail inválido"),
  password: z.string().min(8, "Senha deve ter pelo menos 8 caracteres").max(200),
  name: z.string().trim().min(1).max(120).optional(),
});

const loginSchema = z.object({
  email: z.string().email("E-mail inválido"),
  password: z.string().min(1, "Senha é obrigatória"),
});

const createUserSchema = z.object({
  email: z.string().email("E-mail inválido"),
  password: z.string().min(8, "Senha deve ter pelo menos 8 caracteres").max(200),
  name: z.string().trim().min(1).max(120).optional(),
  role: z.enum(["admin", "operator", "viewer"]),
});

function bearerToken(req: Request): string | undefined {
  const header = req.headers.authorization;
  return typeof header === "string" && header.startsWith("Bearer ")
    ? header.slice(7).trim()
    : undefined;
}

export function createAuthRouter(container: AppContainer): Router {
  const router = Router();
  const { authenticate, authorize } = createAuthMiddleware(container.auth);

  router.post(
    "/register",
    validateBody(registerSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const result = await container.auth.registerFirstAdmin(
        req.body as z.infer<typeof registerSchema>
      );
      if (!result.ok) {
        throw new HttpError(409, "REGISTRATION_CLOSED", result.error.message);
      }
      await container.audit.record({
        actor: result.value.email,
        action: "auth.register",
        resourceType: "user",
        resourceId: result.value.id,
      });
      res.status(201).json(createApiResponse(result.value));
    })
  );

  router.post(
    "/login",
    validateBody(loginSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const { email, password } = req.body as z.infer<typeof loginSchema>;
      const result = await container.auth.login(email, password);
      if (!result.ok) {
        throw new HttpError(401, "INVALID_CREDENTIALS", result.error.message);
      }
      await container.audit.record({
        actor: result.value.user.email,
        action: "auth.login",
        resourceType: "session",
        resourceId: result.value.user.id,
      });
      res.json(createApiResponse(result.value));
    })
  );

  router.get(
    "/me",
    authenticate,
    asyncHandler(async (req: Request, res: Response) => {
      const token = bearerToken(req);
      const user = token
        ? await container.auth.getUserFromToken(token)
        : undefined;
      if (!user) {
        throw new HttpError(401, "UNAUTHORIZED", "Usuário não encontrado");
      }
      res.json(createApiResponse(user));
    })
  );

  router.post(
    "/users",
    authenticate,
    authorize("admin"),
    validateBody(createUserSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const result = await container.auth.createUser(
        req.body as z.infer<typeof createUserSchema>
      );
      if (!result.ok) {
        const status = /existe/i.test(result.error.message) ? 409 : 400;
        throw new HttpError(status, "USER_CREATE_ERROR", result.error.message);
      }
      await container.audit.record({
        actor: (res.locals.user as { email?: string }).email ?? "admin",
        action: "user.create",
        resourceType: "user",
        resourceId: result.value.id,
        metadata: { role: result.value.role },
      });
      res.status(201).json(createApiResponse(result.value));
    })
  );

  return router;
}
