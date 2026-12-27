/**
 * CLI de migrations: npm run db:migrate (raiz) ou npm run migrate (apps/api).
 */

import { logger } from "../middleware/logger.js";
import { pool, close } from "../services/db.js";
import { runMigrations } from "./migrate.js";

async function main() {
  logger.info("Aplicando migrations");
  const applied = await runMigrations(pool);
  logger.info(
    { count: applied.length, applied },
    applied.length ? "Migrations aplicadas" : "Nenhuma migration pendente"
  );
}

main()
  .catch((error: unknown) => {
    logger.error({ error }, "Falha ao aplicar migrations");
    process.exitCode = 1;
  })
  .finally(async () => {
    await close().catch(() => undefined);
  });
