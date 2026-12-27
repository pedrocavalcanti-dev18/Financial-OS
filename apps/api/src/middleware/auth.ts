/**
 * Middleware de autenticação/autorização JWT e helper de usuário autenticado.
 */

import type { RequestHandler, Response } from "express";
import { createApiError } from "@ai-company-os/shared";
import type { AuthService } from "../services/auth.js";
import type { JwtPayload, UserRole } from "../security/jwt.js";

export interface AuthMiddleware {
  authenticate: RequestHandler;
  authorize: (...roles: UserRole[]) => RequestHandler;
}

export function createAuthMiddleware(auth: AuthService): AuthMiddleware {
  const authenticate: RequestHandler = (req, res, next) => {
    const header = req.headers.authorization;
    const token =
      typeof header === "string" && header.startsWith("Bearer ")
        ? header.slice(7).trim()
        : undefined;
    const payload = token ? auth.verifyRequestToken(token) : null;
    if (!payload) {
      res
        .status(401)
        .json(
          createApiError(
            "UNAUTHORIZED",
            "Token JWT ausente ou inválido",
            401
          )
        );
      return;
    }
    res.locals.user = payload;
    next();
  };

  const authorize =
    (...roles: UserRole[]): RequestHandler =>
    (_req, res, next) => {
      const user = res.locals.user as JwtPayload | undefined;
      if (!user || !roles.includes(user.role)) {
        res
          .status(403)
          .json(
            createApiError(
              "FORBIDDEN",
              "Permissão insuficiente para esta operação",
              403
            )
          );
        return;
      }
      next();
    };

  return { authenticate, authorize };
}

export function getAuthUser(res: Response): JwtPayload | undefined {
  return res.locals.user as JwtPayload | undefined;
}
