/**
 * @ai-company-os/model-router/in-memory-repository
 */

import type { ModelRoute, ModelRouteRepository } from "./types.js";

export class InMemoryModelRouteRepository implements ModelRouteRepository {
  private routes = new Map<string, ModelRoute>();

  async list(): Promise<ModelRoute[]> {
    return Array.from(this.routes.values()).sort((a, b) =>
      a.createdAt.localeCompare(b.createdAt)
    );
  }

  async create(route: ModelRoute): Promise<ModelRoute> {
    this.routes.set(route.id, { ...route });
    return { ...route };
  }

  async remove(id: string): Promise<boolean> {
    return this.routes.delete(id);
  }
}
