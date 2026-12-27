/**
 * Rotas de tarefas/delegações (Ordem 003): criação, árvore, histórico,
 * mensagens, cancelamento e execução.
 */

import { type Request, type Response, Router } from "express";
import { z } from "zod";
import { createApiResponse } from "@ai-company-os/shared";
import { TASK_MESSAGE_TYPES, type Task } from "@ai-company-os/task-engine";
import { validateBody } from "../middleware/validate.js";
import { asyncHandler } from "../middleware/asyncHandler.js";
import { createAuthMiddleware, getAuthUser } from "../middleware/auth.js";
import { HttpError } from "../errors.js";
import type { AppContainer } from "../services/container.js";
import { recordAudit, statusFromMessage } from "./helpers.js";

const createTaskSchema = z.object({
  title: z.string().trim().min(1, "title é obrigatório").max(200),
  description: z.string().max(20000).optional(),
  objective: z.string().max(4000).optional(),
  expectedFormat: z.string().max(2000).optional(),
  agentId: z.string().trim().min(1).nullable().optional().default(null),
  priority: z.enum(["low", "medium", "high", "critical"]).optional(),
  parentId: z.string().trim().min(1).nullable().optional(),
  dependencies: z.array(z.string().min(1)).max(20).optional(),
  idempotencyKey: z.string().trim().min(1).max(160).optional(),
  maxAttempts: z.coerce.number().int().min(1).max(10).optional(),
  deadline: z.string().datetime().optional(),
});

const messageSchema = z.object({
  fromAgentId: z.string().trim().min(1),
  toAgentId: z.string().trim().min(1),
  type: z.enum(TASK_MESSAGE_TYPES as unknown as [string, ...string[]]),
  content: z.string().trim().min(1).max(4000),
  metadata: z.record(z.unknown()).optional(),
});

const updateTaskStatusSchema = z.object({
  status: z.enum([
    "pending",
    "running",
    "completed",
    "failed",
    "blocked",
    "cancelled",
  ]),
  error: z.string().max(2000).optional(),
});

type CreateTaskBody = z.infer<typeof createTaskSchema>;

function buildTree(task: Task, all: Task[]): Record<string, unknown> {
  const byParent = new Map<string | null, Task[]>();
  for (const t of all) {
    const key = t.parentId ?? null;
    byParent.set(key, [...(byParent.get(key) ?? []), t]);
  }
  const build = (node: Task, seen: Set<string>): Record<string, unknown> => {
    seen.add(node.id);
    const children = (byParent.get(node.id) ?? [])
      .filter((c) => !seen.has(c.id))
      .map((c) => build(c, seen));
    return { task: node, children };
  };
  return build(task, new Set());
}

export function createTasksRouter(container: AppContainer): Router {
  const router = Router();
  const { authenticate, authorize } = createAuthMiddleware(container.auth);
  const canWrite = authorize("admin", "operator");

  router.use(authenticate);

  router.get(
    "/",
    asyncHandler(async (req: Request, res: Response) => {
      let tasks = await container.taskEngine.listTasks();
      const { assigneeId, status, rootId, parentId } = req.query;
      if (typeof assigneeId === "string" && assigneeId) {
        tasks = tasks.filter((t) => t.agentId === assigneeId);
      }
      if (typeof status === "string" && status) {
        tasks = tasks.filter((t) => t.status === status);
      }
      if (typeof rootId === "string" && rootId) {
        tasks = tasks.filter((t) => t.rootId === rootId);
      }
      if (typeof parentId === "string" && parentId) {
        tasks = tasks.filter((t) => t.parentId === parentId);
      }
      res.json(createApiResponse(tasks));
    })
  );

  router.post(
    "/",
    canWrite,
    validateBody(createTaskSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const body = req.body as CreateTaskBody;
      const result = await container.taskEngine.createTask({
        ...body,
        requestedBy: body.agentId ? (getAuthUser(res)?.email ?? "owner") : (getAuthUser(res)?.email ?? "owner"),
      });
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message),
          "TASK_CREATE_ERROR",
          result.error.message
        );
      }
      await recordAudit(container, res, "task.create", "task", result.value.id, {
        agentId: result.value.agentId,
        parentId: result.value.parentId,
      });
      res.status(201).json(createApiResponse(result.value));
    })
  );

  router.get(
    "/:id",
    asyncHandler(async (req: Request, res: Response) => {
      const task = await container.taskEngine.getTask(req.params.id);
      if (!task) {
        throw new HttpError(
          404,
          "TASK_NOT_FOUND",
          `Tarefa não encontrada: ${req.params.id}`
        );
      }
      res.json(createApiResponse(task));
    })
  );

  router.patch(
    "/:id/status",
    canWrite,
    validateBody(updateTaskStatusSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const body = req.body as z.infer<typeof updateTaskStatusSchema>;
      const actor = getAuthUser(res)?.email ?? "owner";
      const before = await container.taskEngine.getTask(req.params.id);
      if (!before) {
        throw new HttpError(
          404,
          "TASK_NOT_FOUND",
          `Tarefa não encontrada: ${req.params.id}`
        );
      }
      const result = await container.taskEngine.setTaskStatus(
        req.params.id,
        body.status,
        body.error,
        actor
      );
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message, 400),
          "TASK_STATUS_ERROR",
          result.error.message
        );
      }
      await recordAudit(
        container,
        res,
        "task.status.update",
        "task",
        req.params.id,
        {
          from: before.status,
          to: result.value.status,
          ...(body.error !== undefined ? { error: body.error } : {}),
        }
      );
      res.json(createApiResponse(result.value));
    })
  );

  router.get(
    "/:id/tree",
    asyncHandler(async (req: Request, res: Response) => {
      const task = await container.taskEngine.getTask(req.params.id);
      if (!task) {
        throw new HttpError(
          404,
          "TASK_NOT_FOUND",
          `Tarefa não encontrada: ${req.params.id}`
        );
      }
      const all = await container.taskEngine.listTasksByRoot(
        task.rootId ?? task.id
      );
      res.json(createApiResponse(buildTree(task, all)));
    })
  );

  router.get(
    "/:id/executions",
    asyncHandler(async (req: Request, res: Response) => {
      const task = await container.taskEngine.getTask(req.params.id);
      if (!task) {
        throw new HttpError(
          404,
          "TASK_NOT_FOUND",
          `Tarefa não encontrada: ${req.params.id}`
        );
      }
      res.json(
        createApiResponse(
          await container.taskEngine.listExecutions(req.params.id)
        )
      );
    })
  );

  router.get(
    "/:id/history",
    asyncHandler(async (req: Request, res: Response) => {
      const task = await container.taskEngine.getTask(req.params.id);
      if (!task) {
        throw new HttpError(
          404,
          "TASK_NOT_FOUND",
          `Tarefa não encontrada: ${req.params.id}`
        );
      }
      res.json(
        createApiResponse(await container.taskEngine.listHistory(req.params.id))
      );
    })
  );

  router.get(
    "/:id/messages",
    asyncHandler(async (req: Request, res: Response) => {
      const task = await container.taskEngine.getTask(req.params.id);
      if (!task) {
        throw new HttpError(
          404,
          "TASK_NOT_FOUND",
          `Tarefa não encontrada: ${req.params.id}`
        );
      }
      res.json(
        createApiResponse(await container.taskEngine.listMessages(req.params.id))
      );
    })
  );

  router.post(
    "/:id/messages",
    canWrite,
    validateBody(messageSchema),
    asyncHandler(async (req: Request, res: Response) => {
      const body = req.body as z.infer<typeof messageSchema>;
      const result = await container.taskEngine.postMessage(
        req.params.id,
        body.fromAgentId,
        body.toAgentId,
        body.type as (typeof TASK_MESSAGE_TYPES)[number],
        body.content,
        body.metadata
      );
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message, 400),
          "TASK_MESSAGE_ERROR",
          result.error.message
        );
      }
      await recordAudit(
        container,
        res,
        "task.message",
        "task",
        req.params.id,
        { type: body.type }
      );
      res.status(201).json(createApiResponse(result.value));
    })
  );

  router.post(
    "/:id/cancel",
    canWrite,
    asyncHandler(async (req: Request, res: Response) => {
      const actor = getAuthUser(res)?.email ?? "owner";
      const result = await container.taskEngine.cancelTask(
        req.params.id,
        actor
      );
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message, 400),
          "TASK_CANCEL_ERROR",
          result.error.message
        );
      }
      await recordAudit(container, res, "task.cancel", "task", req.params.id);
      res.json(createApiResponse(result.value));
    })
  );

  router.post(
    "/:id/execute",
    canWrite,
    asyncHandler(async (req: Request, res: Response) => {
      const result = await container.taskEngine.executeTask(req.params.id);
      await recordAudit(container, res, "task.execute", "task", req.params.id, {
        outcome: result.ok ? "completed" : "failed",
        ...(result.ok ? {} : { error: result.error.message }),
      });
      if (!result.ok) {
        throw new HttpError(
          statusFromMessage(result.error.message, 400),
          "TASK_EXECUTE_ERROR",
          result.error.message
        );
      }
      res.json(createApiResponse(result.value));
    })
  );

  return router;
}
