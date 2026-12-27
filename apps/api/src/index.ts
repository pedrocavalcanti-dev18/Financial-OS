/**
 * Bootstrap da API AI Company OS (Ordem 003).
 * Abre a porta imediatamente, aplica migrations (postgres), faz seed da
 * hierarquia, recupera tarefas interrompidas e expõe /health real.
 */

import { resolve } from "node:path";
import { createApp } from "./app.js";
import { env } from "./config/env.js";
import { pool, close as closeDb } from "./services/db.js";
import { close as closeRedis } from "./services/redis.js";
import { createContainer } from "./services/container.js";
import {
  EMBEDDING_DIM,
  OpenAICompatibleEmbeddingProvider,
} from "@ai-company-os/memory-engine";
import { runMigrations } from "./db/migrate.js";
import { logger } from "./middleware/logger.js";

const repoRoot = resolve(__dirname, "../../..");

const embeddingProvider =
  env.EMBEDDING_PROVIDER === "openai-compatible"
    ? new OpenAICompatibleEmbeddingProvider({
        apiKey: env.EMBEDDING_API_KEY as string,
        model: env.EMBEDDING_MODEL,
        baseUrl: env.EMBEDDING_BASE_URL,
        dimensions: EMBEDDING_DIM,
        timeoutMs: env.EMBEDDING_TIMEOUT_MS,
      })
    : undefined;

const container = createContainer({
  persistence: env.PERSISTENCE,
  pool: env.PERSISTENCE === "postgres" ? pool : undefined,
  jwtSecret: env.JWT_SECRET,
  jwtExpiresIn: env.JWT_EXPIRES_IN,
  opencodeTimeoutMs: env.OPENCODE_TIMEOUT_MS,
  executionAdapter: env.EXECUTION_ADAPTER,
  commandCode: {
    model: env.COMMAND_CODE_MODEL,
    effort: env.COMMAND_CODE_EFFORT,
    timeoutMs: env.COMMAND_CODE_TIMEOUT_MS,
    cwd: env.COMMAND_CODE_CWD ?? repoRoot,
  },
  maxConcurrent: env.ORCHESTRATOR_MAX_CONCURRENT,
  embeddingProvider,
});

const app = createApp(container);

const server = app.listen(env.PORT, () => {
  const describe = container.adapter.describe?.();
  logger.info(
    {
      port: env.PORT,
      env: env.NODE_ENV,
      persistence: env.PERSISTENCE,
      adapter: container.adapter.name,
      model: describe?.model,
    },
    "API AI Company OS iniciada"
  );
});

async function warmup(): Promise<void> {
  if (env.PERSISTENCE === "postgres") {
    try {
      const applied = await runMigrations(pool);
      logger.info({ applied }, "Migrations verificadas");
    } catch (err) {
      logger.warn({ err }, "Falha ao aplicar migrations");
    }
    await pool
      .query("SELECT 1")
      .catch((err: unknown) =>
        logger.warn({ err }, "PostgreSQL indisponível no boot")
      );
  }

  await container.memoryEngine.ensureSchema?.().catch((err: unknown) => {
    logger.warn({ err }, "Não foi possível inicializar o schema de memória");
  });

  try {
    const created = await container.agentRegistry.seedDefaultAgents();
    logger.info(
      { created: created.map((a) => a.id) },
      "Seed da hierarquia verificado"
    );
  } catch (err) {
    logger.warn({ err }, "Não foi possível executar seed dos agentes");
  }

  try {
    const recovered = await container.taskEngine.recoverInterruptedTasks();
    if (recovered.requeued.length + recovered.failed.length > 0) {
      logger.info(recovered, "Tarefas interrompidas recuperadas");
    }
  } catch (err) {
    logger.warn({ err }, "Falha ao recuperar tarefas interrompidas");
  }
}

void warmup();

let shuttingDown = false;

async function shutdown(signal: string) {
  if (shuttingDown) return;
  shuttingDown = true;
  logger.info({ signal }, "Encerrando API");
  server.close();
  await container.close().catch(() => undefined);
  await Promise.allSettled([closeDb(), closeRedis()]);
  process.exit(0);
}

process.on("SIGTERM", () => void shutdown("SIGTERM"));
process.on("SIGINT", () => void shutdown("SIGINT"));
