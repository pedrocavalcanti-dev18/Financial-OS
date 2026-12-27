/**
 * Rotas de agentes (Ordem 003): registro, administração, hierarquia,
 * instruções versionadas, histórico e tarefas do agente.
 */

import { type Request, type Response, Router } from "express";
import { z } from "zod";
import { createApiResponse } from "@ai-company-os/shared";
import { validateBody } from "../middleware/validate.js";
import { asyncHandler } from "../middleware/asyncHandler.js";
import { createAuthMiddleware, getAuthUser } from "../middleware/auth.js";
import { HttpError } from "../errors.js";
import type { AppContainer } from "../services/container.js";
import { recordAudit, statusFromMessage } from "./helpers.js";

const ID_RE = /^[a-z0-9][a-z0-9_-]{1,60}$/;

const modelSchema = z.object({
  provider: z.string().trim().min(1).optional(),
  model: z.string().trim().min(1),
  effort: z.enum(["off", "low", "medium", "high", "max"]).optional(),
});

const limitsSchema = z.object({
  maxTurns: z.coerce.number().int().min(1).max(1000).optional(),
  timeoutMs: z.coerce.number().int().min(1000).optional(),
  maxAttempts: z.coerce.number().int().min(1).max(10).optional(),
  maxDepth: z.coerce.number().int().min(0).max(10).optional(),
  maxConcurrentTasks: z.coerce.number().int().min(1).max(10).optional(),
});

const memoryScopesSchema = z
  .array(z.enum(["individual", "department", "project", "shared"]))
  .optional();

const levelSchema = z.union([z.literal(1), z.literal(2), z.literal(3)]);
const statusSchema = z.enum([
  "CREATED",
  "IDLE",
  "WORKING",
  "WAITING",
  "REVIEW",
  "PAUSED",
  "ERROR",
  "DISABLED",
]);

const createAgentSchema = z.object({
  id: z.string().regex(ID_RE, "ID inválido").optional(),
  name: z.string().trim().min(1).max(120),
  role: z.string().trim().min(1).max(120),
  title: z.string().trim().min(1).max(160).optional(),
  department: z.string().trim().min(1).max(120),
  description: z.string().max(2000).optional(),
  objective: z.string().max(2000).optional(),
  responsibilities: z.array(z.string().min(1)).max(30).optional(),
  instructions: z.string().max(20000).optional(),
  reportsTo: z.string().min(1).nullable().optional(),
  allowedTools: z.array(z.string().min(1)).max(30).optional(),
  memoryScopes: memoryScopesSchema,
  model: modelSchema.optional(),
  limits: limitsSchema.optional(),
  level: levelSchema.optional(),
  status: statusSchema.optional(),
});

const updateAgentSchema = z.object({
  name: z.string().trim().min(1).max(120).optional(),
  role: z.string().trim().min(1).max(120).optional(),
  title: z.string().trim().min(1).max(160).optional(),
  department: z.string().trim().min(1).max(120).optional(),
  description: z.string().max(2000).optional(),
  objective: z.string().max(2000).optional(),
  responsibilities: z.array(z.string().min(1)).max(30).optional(),
  reportsTo: z.string().min(1).nullable().optional(),
  allowedTools: z.array(z.string().min(1)).max(30).optional(),
  memoryScopes: memoryScopesSchema,
  model: modelSchema.optional(),
  limits: limitsSchema.optional(),
  level: levelSchema.optional(),
});

const instructionsSchema = z.object({
  instructions: z.string().trim().min(1).max(20000),
});

type CreateAgentBody = z.infer<typeof createAgentSchema>;
type UpdateAgentBody = z.infer<typeof updateAgentSchema>;

export function createAgentsRouter(container: AppContainer): Router {
  const router = Router();
  const { authenticate, authorize } = createAuthMiddleware(container.auth);
  const canWrite = authorize("admin", "operator");
  const ownerOnly = authorize("admin");

  router.use(authenticate);

  router.get(
    "/",
    asyncHandler(async (_req: Request, res: Response) => {
      const agents = await container.agentRegistry.listAgents();
      res.json(createApiResponse(agents));
    })
  );

  router.post(
    "/",
    ownerOnly,
    validateBody(createAgentSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const body = req.body as CreateAgentBody;
      const actor = getAuthUser(res)?.email ?? "owner";
      const result = await container.agentRegistry.createAgent({
        ...body,
        createdBy: actor,
      });
      if (!result.ok) {
        throw new HttpError(400, "AGENT_CREATE_ERROR", result.error.message);
      }
      await recordAudit(container, res, "agent.create", "agent", result.value.id, {
        role: result.value.role,
        department: result.value.department,
      });
      res.status(201).json(createApiResponse(result.value));
    })
  );

  router.get(
    "/:id",
    asyncHandler(async (req: Request, res: Response) => {
      const agent = await container.agentRegistry.getAgent(req.params.id);
      if (!agent) {
        throw new HttpError(
          404,
          "AGENT_NOT_FOUND",
          `Agente não encontrado: ${req.params.id}`
        );
      }
      res.json(createApiResponse(agent));
    })
  );

  router.patch(
    "/:id",
    ownerOnly,
    validateBody(updateAgentSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const actor = getAuthUser(res)?.email ?? "owner";
      const result = await container.agentRegistry.updateAgent(
        req.params.id,
        req.body as UpdateAgentBody,
        actor
      );
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message),
          "AGENT_UPDATE_ERROR",
          result.error.message
        );
      }
      await recordAudit(container, res, "agent.update", "agent", result.value.id);
      res.json(createApiResponse(result.value));
    })
  );

  router.put(
    "/:id/instructions",
    ownerOnly,
    validateBody(instructionsSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const actor = getAuthUser(res)?.email ?? "owner";
      const { instructions } = req.body as z.infer<typeof instructionsSchema>;
      const result = await container.agentRegistry.updateInstructions(
        req.params.id,
        instructions,
        actor
      );
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message),
          "AGENT_INSTRUCTIONS_ERROR",
          result.error.message
        );
      }
      await recordAudit(
        container,
        res,
        "agent.instructions.update",
        "agent",
        result.value.id,
        { version: result.value.instructionsVersion }
      );
      res.json(createApiResponse(result.value));
    })
  );

  router.get(
    "/:id/instruction-versions",
    asyncHandler(async (req: Request, res: Response) => {
      const agent = await container.agentRegistry.getAgent(req.params.id);
      if (!agent) {
        throw new HttpError(
          404,
          "AGENT_NOT_FOUND",
          `Agente não encontrado: ${req.params.id}`
        );
      }
      const versions = await container.agentRegistry.listInstructionVersions(
        req.params.id
      );
      res.json(createApiResponse(versions));
    })
  );

  router.get(
    "/:id/history",
    asyncHandler(async (req: Request, res: Response) => {
      const agent = await container.agentRegistry.getAgent(req.params.id);
      if (!agent) {
        throw new HttpError(
          404,
          "AGENT_NOT_FOUND",
          `Agente não encontrado: ${req.params.id}`
        );
      }
      const history = await container.agentRegistry.listHistory(req.params.id);
      res.json(createApiResponse(history));
    })
  );

  router.get(
    "/:id/tasks",
    asyncHandler(async (req: Request, res: Response) => {
      const agent = await container.agentRegistry.getAgent(req.params.id);
      if (!agent) {
        throw new HttpError(
          404,
          "AGENT_NOT_FOUND",
          `Agente não encontrado: ${req.params.id}`
        );
      }
      const tasks = (await container.taskEngine.listTasks()).filter(
        (t) => t.agentId === req.params.id
      );
      res.json(createApiResponse(tasks));
    })
  );

  const statusRoutes: Array<{
    path: string;
    action: string;
    run: (id: string, actor: string) => Promise<{ ok: boolean; error?: Error; value?: unknown }>;
  }> = [
    {
      path: "/:id/pause",
      action: "agent.pause",
      run: (id, actor) => container.agentRegistry.pauseAgent(id, actor),
    },
    {
      path: "/:id/activate",
      action: "agent.activate",
      run: (id, actor) => container.agentRegistry.activateAgent(id, actor),
    },
    {
      path: "/:id/disable",
      action: "agent.disable",
      run: (id, actor) => container.agentRegistry.disableAgent(id, actor),
    },
  ];

  for (const route of statusRoutes) {
    router.post(
      route.path,
      ownerOnly,
      asyncHandler(async (req: Request, res: Response) => {
        const actor = getAuthUser(res)?.email ?? "owner";
        const result = await route.run(req.params.id, actor);
        if (!result.ok) {
          throw new HttpError(
            statusFromMessage(result.error?.message ?? "", 400),
            "AGENT_STATUS_ERROR",
            result.error?.message ?? "Erro ao alterar status"
          );
        }
        await recordAudit(container, res, route.action, "agent", req.params.id);
        res.json(createApiResponse(result.value));
      })
    );
  }

  router.post(
    "/:id/start",
    canWrite,
    asyncHandler(async (req: Request, res: Response) => {
      const actor = getAuthUser(res)?.email ?? "system";
      const result = await container.agentRuntime.startAgent(
        req.params.id,
        actor
      );
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message),
          "AGENT_START_ERROR",
          result.error.message
        );
      }
      await recordAudit(container, res, "agent.start", "agent", result.value.id);
      res.json(createApiResponse(result.value));
    })
  );

  router.post(
    "/:id/stop",
    canWrite,
    asyncHandler(async (req: Request, res: Response) => {
      const actor = getAuthUser(res)?.email ?? "owner";
      const result = await container.agentRuntime.stopAgent(
        req.params.id,
        actor
      );
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message),
          "AGENT_STOP_ERROR",
          result.error.message
        );
      }
      await recordAudit(container, res, "agent.stop", "agent", result.value.id);
      res.json(createApiResponse(result.value));
    })
  );

  router.delete(
    "/:id",
    ownerOnly,
    asyncHandler(async (req: Request, res: Response) => {
      const actor = getAuthUser(res)?.email ?? "owner";
      const result = await container.agentRegistry.deleteAgent(
        req.params.id,
        actor
      );
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message),
          "AGENT_DELETE_ERROR",
          result.error.message
        );
      }
      await recordAudit(container, res, "agent.delete", "agent", result.value.id);
      res.json(createApiResponse(result.value));
    })
  );

  return router;
}
