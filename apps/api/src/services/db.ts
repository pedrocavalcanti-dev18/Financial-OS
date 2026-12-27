/**
 * Configuração de conexão com PostgreSQL (pg).
 * Pool único compartilhado pela API e pelos pacotes de domínio.
 */

import { Pool } from "pg";
import { env } from "../config/env.js";
import pino from "pino";

const logger = pino({ name: "ai-company-os:db" });

export const pool = new Pool({
  connectionString: env.DATABASE_URL,
  max: 10,
  idleTimeoutMillis: 30000,
  connectionTimeoutMillis: 2000,
  query_timeout: 5000,
});

pool.on("connect", () => {
  logger.info("PostgreSQL conectado");
});

pool.on("error", (err: Error) => {
  logger.error(err, "Erro inesperado no pool do PostgreSQL");
});

export async function query(text: string, params?: unknown[]) {
  const start = Date.now();
  try {
    const result = await pool.query(text, params);
    const duration = Date.now() - start;
    logger.debug({ text, duration, rows: result.rowCount }, "query executada");
    return result;
  } catch (err) {
    logger.error({ err, text }, "erro ao executar query");
    throw err;
  }
}

export async function healthcheck(timeoutMs = 2500): Promise<boolean> {
  let timer: NodeJS.Timeout | undefined;
  try {
    await Promise.race([
      pool.query("SELECT 1"),
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error("db healthcheck timeout")), timeoutMs);
      }),
    ]);
    return true;
  } catch {
    return false;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

export async function close(): Promise<void> {
  await pool.end();
}
