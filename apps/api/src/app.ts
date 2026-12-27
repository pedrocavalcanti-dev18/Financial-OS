/**
 * Montagem da aplicação Express (sem abrir porta).
 * Recebe o container de dependências para permitir testes de integração.
 */

import express, { type Application } from "express";
import cors from "cors";
import helmet from "helmet";
import { APP_NAME, APP_VERSION, createApiError } from "@ai-company-os/shared";
import { env } from "./config/env.js";
import { requestLogger } from "./middleware/logger.js";
import { errorHandler } from "./middleware/errorHandler.js";
import { createHealthRouter } from "./routes/health.js";
import { createAuthRouter } from "./routes/auth.js";
import { createAgentsRouter } from "./routes/agents.js";
import { createTasksRouter } from "./routes/tasks.js";
import { createMemoryRouter } from "./routes/memory.js";
import { createModelsRouter } from "./routes/models.js";
import { createAuditRouter } from "./routes/audit.js";
import { createOrdersRouter } from "./routes/orders.js";
import { createApprovalsRouter } from "./routes/approvals.js";
import type { AppContainer } from "./services/container.js";

export function createApp(container: AppContainer): Application {
  const app = express();

  app.disable("x-powered-by");
  app.use(helmet());
  app.use(cors({ origin: env.DASHBOARD_URL }));
  app.use(express.json({ limit: "1mb" }));
  app.use(requestLogger);

  app.use("/health", createHealthRouter(container.persistence, container.adapter.name));
  app.use("/auth", createAuthRouter(container));
  app.use("/agents", createAgentsRouter(container));
  app.use("/tasks", createTasksRouter(container));
  app.use("/orders", createOrdersRouter(container));
  app.use("/approvals", createApprovalsRouter(container));
  app.use("/memory", createMemoryRouter(container));
  app.use("/models", createModelsRouter(container));
  app.use("/audit", createAuditRouter(container));

  app.get("/", (_req, res) => {
    const describe = container.adapter.describe?.();
    res.json({
      name: APP_NAME,
      api: "API",
      version: APP_VERSION,
      status: "running",
      persistence: container.persistence,
      adapter: container.adapter.name,
      ...(describe?.model ? { model: describe.model } : {}),
    });
  });

  app.use((_req, res) => {
    res
      .status(404)
      .json(createApiError("ROUTE_NOT_FOUND", "Rota não encontrada", 404));
  });

  app.use(errorHandler);

  return app;
}
