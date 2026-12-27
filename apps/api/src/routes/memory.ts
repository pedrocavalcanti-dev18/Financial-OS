/**
 * Rotas de memória vetorial com escopos/permissões (Ordem 003).
 */

import { type Request, type Response, Router } from "express";
import { z } from "zod";
import { EMBEDDING_DIM, type MemoryScope } from "@ai-company-os/memory-engine";
import { createApiResponse } from "@ai-company-os/shared";
import { validateBody } from "../middleware/validate.js";
import { asyncHandler } from "../middleware/asyncHandler.js";
import { createAuthMiddleware, getAuthUser } from "../middleware/auth.js";
import { HttpError } from "../errors.js";
import type { AppContainer } from "../services/container.js";
import { recordAudit } from "./helpers.js";

const scopeEnum = z.enum(["individual", "department", "project", "shared"]);

const searchMemorySchema = z.object({
  agentId: z.string().trim().min(1, "agentId é obrigatório"),
  query: z.string().trim().min(1, "query é obrigatório"),
  limit: z.coerce.number().int().min(1).max(50).optional(),
  scopes: z.array(scopeEnum).nonempty().optional(),
  department: z.string().trim().min(1).optional(),
  projectId: z.string().trim().min(1).optional(),
});

const storeMemorySchema = z.object({
  agentId: z.string().trim().min(1, "agentId é obrigatório"),
  content: z.string().trim().min(1, "content é obrigatório"),
  embedding: z
    .array(z.number().finite())
    .length(
      EMBEDDING_DIM,
      `embedding deve ter exatamente ${EMBEDDING_DIM} dimensões`
    )
    .optional(),
  scope: scopeEnum.optional(),
  department: z.string().trim().min(1).optional(),
  projectId: z.string().trim().min(1).optional(),
  source: z.string().trim().min(1).max(300).optional(),
  confidence: z.coerce.number().min(0).max(1).optional(),
  context: z.record(z.unknown()).optional(),
});

type SearchMemoryBody = z.infer<typeof searchMemorySchema>;
type StoreMemoryBody = z.infer<typeof storeMemorySchema>;

async function resolveAccess(
  container: AppContainer,
  agentId: string,
  requestedScopes: MemoryScope[] | undefined,
  userRole: string | undefined
): Promise<{
  scopes: MemoryScope[];
  department?: string;
  agentMemoryScopes: MemoryScope[];
}> {
  const agent = await container.agentRegistry.getAgent(agentId);
  const agentScopes: MemoryScope[] = agent?.memoryScopes ?? [
    "individual",
    "department",
    "shared",
  ];
  const scopes = requestedScopes ?? agentScopes;

  if (userRole !== "admin" && agent) {
    const forbidden = scopes.filter((s) => !agentScopes.includes(s));
    if (forbidden.length > 0) {
      throw new HttpError(
        403,
        "MEMORY_SCOPE_FORBIDDEN",
        `Escopos não autorizados para ${agentId}: ${forbidden.join(", ")}`
      );
    }
  }

  return {
    scopes,
    ...(agent?.department ? { department: agent.department } : {}),
    agentMemoryScopes: agentScopes,
  };
}

function authorizeDepartment(
  access: { department?: string },
  requestedDepartment: string | undefined,
  userRole: string | undefined
): string | undefined {
  if (!access.department) return requestedDepartment;
  if (userRole === "admin") {
    return requestedDepartment ?? access.department;
  }
  if (
    requestedDepartment !== undefined &&
    requestedDepartment !== access.department
  ) {
    throw new HttpError(
      403,
      "MEMORY_DEPARTMENT_FORBIDDEN",
      `Departamento não autorizado para este agente: ${requestedDepartment}`
    );
  }
  return access.department;
}

async function generateEmbedding(
  container: AppContainer,
  text: string
): Promise<number[]> {
  if (!container.embeddingProvider) {
    throw new HttpError(
      503,
      "EMBEDDINGS_NOT_CONFIGURED",
      "Nenhum provedor de embeddings configurado (EMBEDDING_PROVIDER=disabled). Configure um provedor compatível para gerar embeddings reais."
    );
  }
  try {
    const embedding = await container.embeddingProvider.embed(text);
    if (
      !Array.isArray(embedding) ||
      embedding.length !== EMBEDDING_DIM ||
      !embedding.every(
        (value) => typeof value === "number" && Number.isFinite(value)
      )
    ) {
      throw new Error(
        `vetor inválido: esperado ${EMBEDDING_DIM} números finitos`
      );
    }
    return embedding;
  } catch (error) {
    throw new HttpError(
      502,
      "EMBEDDING_GENERATION_FAILED",
      `Falha ao gerar embedding: ${
        error instanceof Error ? error.message : "erro desconhecido"
      }`
    );
  }
}

export function createMemoryRouter(container: AppContainer): Router {
  const router = Router();
  const { authenticate, authorize } = createAuthMiddleware(container.auth);
  const canWrite = authorize("admin", "operator");

  router.use(authenticate);

  router.post(
    "/search",
    validateBody(searchMemorySchema),
    asyncHandler(async (req: Request, res: Response) => {
      const body = req.body as SearchMemoryBody;
      const role = getAuthUser(res)?.role;
      const access = await resolveAccess(
        container,
        body.agentId,
        body.scopes as MemoryScope[] | undefined,
        role
      );
      const department = authorizeDepartment(access, body.department, role);
      let results;
      if (container.embeddingProvider) {
        const queryEmbedding = await generateEmbedding(container, body.query);
        results = await container.memoryEngine.search({
          agentId: body.agentId,
          query: body.query,
          limit: body.limit ?? 5,
          scopes: access.scopes,
          department,
          projectId: body.projectId,
          queryEmbedding,
        });
      } else if (container.persistence === "memory") {
        results = await container.memoryEngine.search({
          agentId: body.agentId,
          query: body.query,
          limit: body.limit ?? 5,
          scopes: access.scopes,
          department,
          projectId: body.projectId,
        });
      } else {
        throw new HttpError(
          503,
          "EMBEDDINGS_NOT_CONFIGURED",
          "Nenhum provedor de embeddings configurado (EMBEDDING_PROVIDER=disabled). A busca semântica em PostgreSQL está indisponível."
        );
      }
      await recordAudit(container, res, "memory.search", "memory", null, {
        agentId: body.agentId,
        scopes: access.scopes,
        count: results.length,
      });
      res.json(createApiResponse(results));
    })
  );

  router.post(
    "/",
    canWrite,
    validateBody(storeMemorySchema),
    asyncHandler(async (req: Request, res: Response) => {
      const body = req.body as StoreMemoryBody;
      const scope: MemoryScope = body.scope ?? "individual";
      const role = getAuthUser(res)?.role;
      const access = await resolveAccess(
        container,
        body.agentId,
        [scope],
        role
      );
      if (!access.agentMemoryScopes.includes(scope)) {
        throw new HttpError(
          403,
          "MEMORY_SCOPE_FORBIDDEN",
          `Escopo "${scope}" não é permitido para o agente ${body.agentId}`
        );
      }
      const department = authorizeDepartment(access, body.department, role);
      const embedding =
        body.embedding ?? (await generateEmbedding(container, body.content));
      const memory = await container.memoryEngine.storeMemory({
        agentId: body.agentId,
        content: body.content,
        embedding,
        scope,
        department,
        projectId: body.projectId,
        source: body.source ?? "api",
        confidence: body.confidence,
        context: body.context,
      });
      await recordAudit(
        container,
        res,
        `memory.store.${scope}`,
        "memory",
        memory.id,
        { agentId: memory.agentId, scope }
      );
      res.status(201).json(createApiResponse(memory));
    })
  );

  router.get(
    "/by-id/:id",
    asyncHandler(async (req: Request, res: Response) => {
      const memory = await container.memoryEngine.getMemory(req.params.id);
      if (!memory) {
        throw new HttpError(
          404,
          "MEMORY_NOT_FOUND",
          `Memória não encontrada: ${req.params.id}`
        );
      }
      const role = getAuthUser(res)?.role;
      if (role !== "admin") {
        const agent = await container.agentRegistry.getAgent(memory.agentId);
        const allowed: MemoryScope[] = agent?.memoryScopes ?? [
          "individual",
          "department",
          "shared",
        ];
        if (!allowed.includes(memory.scope)) {
          throw new HttpError(
            403,
            "MEMORY_SCOPE_FORBIDDEN",
            `Escopo "${memory.scope}" não autorizado para o agente ${memory.agentId}`
          );
        }
        if (
          memory.scope === "department" &&
          memory.department &&
          agent?.department &&
          memory.department !== agent.department
        ) {
          throw new HttpError(
            403,
            "MEMORY_DEPARTMENT_FORBIDDEN",
            "Memória de outro departamento não pode ser lida por este usuário"
          );
        }
      }
      await recordAudit(container, res, "memory.read", "memory", memory.id, {
        agentId: memory.agentId,
        scope: memory.scope,
      });
      res.json(createApiResponse(memory));
    })
  );

  router.get(
    "/:agentId",
    asyncHandler(async (req: Request, res: Response) => {
      const scopesParam =
        typeof req.query.scopes === "string" && req.query.scopes
          ? (req.query.scopes
              .split(",")
              .map((s) => s.trim())
              .filter(Boolean) as MemoryScope[])
          : undefined;
      const access = await resolveAccess(
        container,
        req.params.agentId,
        scopesParam,
        getAuthUser(res)?.role
      );
      const memories = await container.memoryEngine.listMemories(
        req.params.agentId,
        20,
        {
          scopes: access.scopes,
          department: access.department,
          ...(typeof req.query.projectId === "string"
            ? { projectId: req.query.projectId }
            : {}),
        }
      );
      await recordAudit(
        container,
        res,
        "memory.list",
        "memory",
        req.params.agentId,
        { scopes: access.scopes, count: memories.length }
      );
      res.json(createApiResponse(memories));
    })
  );

  return router;
}
