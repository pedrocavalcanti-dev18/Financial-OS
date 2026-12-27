/**
 * Endpoint de saúde da API.
 */

import { type Request, type Response, Router } from "express";
import { healthcheck as dbHealth } from "../services/db.js";
import { healthcheck as redisHealth } from "../services/redis.js";
import { HealthStatus } from "@ai-company-os/shared";
import type { PersistenceMode } from "../services/container.js";

export function createHealthRouter(
  persistence: PersistenceMode,
  adapterName = "unknown"
): Router {
  const router = Router();

  router.get("/", async (_req: Request, res: Response) => {
    const [dbOk, redisOk] = await Promise.all([dbHealth(), redisHealth()]);

    const status: HealthStatus = {
      status: dbOk && redisOk ? "ok" : "degraded",
      timestamp: new Date().toISOString(),
      persistence,
      adapter: adapterName,
      services: {
        api: "ok",
        database: dbOk ? "ok" : "down",
        redis: redisOk ? "ok" : "down",
      },
    };

    const httpStatus = status.status === "ok" ? 200 : 503;
    res.status(httpStatus).json(status);
  });

  return router;
}
