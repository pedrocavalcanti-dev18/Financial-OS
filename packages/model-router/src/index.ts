/**
 * @ai-company-os/model-router
 * Roteamento de modelos LLM (prioridade, preferência e fallback por
 * departamento).
 */

export type {
  ModelProvider,
  ModelConfig,
  ModelRoute,
  ModelSelection,
  RegisterRouteInput,
  ResolveRouteInput,
  ModelRouteRepository,
} from "./types.js";

export { MODEL_PROVIDERS } from "./types.js";
export { InMemoryModelRouteRepository } from "./in-memory-repository.js";
export {
  ModelRouterService,
  type ModelRouterServiceOptions,
} from "./service.js";
