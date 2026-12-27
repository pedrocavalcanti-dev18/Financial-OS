/**
 * Tratamento centralizado de erros.
 * Responde no formato ApiResponse<never> (createApiError) e não vaza stack
 * traces nem detalhes internos de erros 5xx fora de desenvolvimento.
 */

import {
  type ErrorRequestHandler,
  type Request,
  type Response,
  type NextFunction,
} from "express";
import { createApiError } from "@ai-company-os/shared";
import { env } from "../config/env.js";
import { logger } from "./logger.js";

interface HttpError extends Error {
  statusCode?: number;
  status?: number;
  code?: string;
  details?: unknown;
}

export const errorHandler: ErrorRequestHandler = (
  err: HttpError,
  _req: Request,
  res: Response,
  _next: NextFunction
) => {
  const statusCode =
    typeof err.statusCode === "number"
      ? err.statusCode
      : typeof err.status === "number"
        ? err.status
        : 500;
  const isOperational = statusCode >= 400 && statusCode < 500;

  if (!isOperational) {
    logger.error(err, "Erro não tratado");
  }

  const code = err.code || (isOperational ? "BAD_REQUEST" : "INTERNAL_SERVER_ERROR");
  const message = isOperational
    ? err.message || "Requisição inválida"
    : "Erro interno do servidor";
  const details = isOperational
    ? err.details
    : env.NODE_ENV === "development"
      ? err.details ?? err.stack
      : undefined;

  res
    .status(statusCode)
    .json(createApiError(code, message, statusCode, details));
};
