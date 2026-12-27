/**
 * Runner de migrations SQL do PostgreSQL.
 * Aplica, em ordem, os arquivos .sql de infrastructure/postgres/migrations
 * ainda não registrados em schema_migrations, cada um em uma transação.
 */

import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import type { Pool } from "pg";

export function getMigrationsDir(): string {
  return resolve(__dirname, "../../../../infrastructure/postgres/migrations");
}

export async function runMigrations(
  pool: Pool,
  directory: string = getMigrationsDir()
): Promise<string[]> {
  await pool.query(
    `CREATE TABLE IF NOT EXISTS schema_migrations (
       version TEXT PRIMARY KEY,
       applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
     )`
  );

  const appliedResult = await pool.query<{ version: string }>(
    `SELECT version FROM schema_migrations`
  );
  const applied = new Set(appliedResult.rows.map((row) => row.version));

  const files = readdirSync(directory)
    .filter((file) => file.endsWith(".sql"))
    .sort();

  const newlyApplied: string[] = [];
  for (const file of files) {
    if (applied.has(file)) continue;
    const sql = readFileSync(resolve(directory, file), "utf8");
    const client = await pool.connect();
    try {
      await client.query("BEGIN");
      await client.query(sql);
      await client.query(
        `INSERT INTO schema_migrations (version) VALUES ($1)`,
        [file]
      );
      await client.query("COMMIT");
      newlyApplied.push(file);
    } catch (error) {
      await client.query("ROLLBACK").catch(() => undefined);
      throw error;
    } finally {
      client.release();
    }
  }
  return newlyApplied;
}
