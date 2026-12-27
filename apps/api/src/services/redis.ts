/**
 * Configuração de conexão com Redis (ioredis).
 * Timeouts curtos para que o endpoint de saúde responda rápido quando o Redis
 * estiver indisponível.
 */

import Redis from "ioredis";
import { env } from "../config/env.js";
import pino from "pino";

const logger = pino({ name: "ai-company-os:redis" });

export const redis = new Redis(env.REDIS_URL, {
  maxRetriesPerRequest: 1,
  lazyConnect: true,
  connectTimeout: 2000,
  commandTimeout: 2000,
  retryStrategy(times) {
    return times > 2 ? null : Math.min(times * 200, 1000);
  },
});

redis.on("connect", () => {
  logger.info("Redis conectado");
});

redis.on("error", (err) => {
  logger.warn({ err }, "Redis indisponível");
});

export async function healthcheck(timeoutMs = 2500): Promise<boolean> {
  let timer: NodeJS.Timeout | undefined;
  try {
    if (redis.status === "ready") {
      const result = await redis.ping();
      return result === "PONG";
    }
    const result = await Promise.race([
      redis.ping(),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error("redis healthcheck timeout")), timeoutMs);
      }),
    ]);
    return result === "PONG";
  } catch {
    return false;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

export async function close(): Promise<void> {
  try {
    if (redis.status === "ready") {
      await redis.quit();
      return;
    }
  } catch {
    // ignora erro no quit e força desconexão abaixo
  }
  redis.disconnect();
}
