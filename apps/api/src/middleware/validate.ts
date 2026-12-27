/**
 * Middleware de validação de dados com Zod.
 * Centraliza a validação do corpo das requisições e devolve 400 padronizado.
 */

import type { RequestHandler } from "express";
import { type ZodError, type ZodTypeAny } from "zod";
import { createApiError } from "@ai-company-os/shared";

function formatIssues(error: ZodError) {
  return error.issues.map((issue) => ({
    path: issue.path.join(".") || "(root)",
    message: issue.message,
  }));
}

export function validateBody<S extends ZodTypeAny>(schema: S): RequestHandler {
  return (req, res, next) => {
    const parsed = schema.safeParse(req.body);
    if (!parsed.success) {
      res
        .status(400)
        .json(
          createApiError(
            "VALIDATION_ERROR",
            "Dados de entrada inválidos",
            400,
            formatIssues(parsed.error)
          )
        );
      return;
    }
    req.body = parsed.data;
    next();
  };
}
