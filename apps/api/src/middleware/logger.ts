/**
 * Middleware de logs estruturados com pino-http.
 */

import { type RequestHandler } from "express";
import pinoHttp from "pino-http";
import pino from "pino";
import { env } from "../config/env.js";

export const logger = pino({
  name: "ai-company-os:api",
  level:
    env.NODE_ENV === "test"
      ? "silent"
      : env.NODE_ENV === "production"
        ? "info"
        : "debug",
  transport:
    env.NODE_ENV === "development"
      ? { target: "pino-pretty", options: { colorize: true } }
      : undefined,
});

export const requestLogger: RequestHandler = pinoHttp({ logger });
