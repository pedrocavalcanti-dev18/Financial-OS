/**
 * Implementação PostgreSQL de ModelRouteRepository.
 */

import type { Pool } from "pg";
import type {
  ModelRoute,
  ModelRouteRepository,
} from "@ai-company-os/model-router";

interface ModelRouteRow {
  id: string;
  provider: ModelRoute["provider"];
  model: string;
  agent_id: string;
  department: string | null;
  priority: number;
  created_at: Date | string;
}

function mapRoute(row: ModelRouteRow): ModelRoute {
  return {
    id: row.id,
    provider: row.provider,
    model: row.model,
    agentId: row.agent_id,
    department: row.department ?? undefined,
    priority: row.priority,
    createdAt:
      row.created_at instanceof Date
        ? row.created_at.toISOString()
        : new Date(row.created_at).toISOString(),
  };
}

export class PostgresModelRouteRepository implements ModelRouteRepository {
  constructor(private readonly pool: Pool) {}

  async list(): Promise<ModelRoute[]> {
    const result = await this.pool.query<ModelRouteRow>(
      `SELECT * FROM model_routes ORDER BY created_at ASC`
    );
    return result.rows.map(mapRoute);
  }

  async create(route: ModelRoute): Promise<ModelRoute> {
    const result = await this.pool.query<ModelRouteRow>(
      `INSERT INTO model_routes (id, provider, model, agent_id, department, priority, created_at)
       VALUES ($1, $2, $3, $4, $5, $6, $7)
       RETURNING *`,
      [
        route.id,
        route.provider,
        route.model,
        route.agentId,
        route.department ?? null,
        route.priority,
        route.createdAt,
      ]
    );
    return mapRoute(result.rows[0]);
  }

  async remove(id: string): Promise<boolean> {
    const result = await this.pool.query(
      `DELETE FROM model_routes WHERE id = $1`,
      [id]
    );
    return (result.rowCount ?? 0) > 0;
  }
}
