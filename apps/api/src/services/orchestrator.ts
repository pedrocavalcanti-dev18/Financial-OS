/**
 * Serviço de aplicação que executa a ordem do proprietário:
 * Chief planeja → gerentes (podem delegar a especialistas) → QA → Chief consolida.
 */

import { ok, err, type Result } from "@ai-company-os/shared";
import type { Agent, AgentRegistryService } from "@ai-company-os/agent-core";
import type {
  Task,
  TaskEngine,
  TaskPriority,
  TaskMessageType,
} from "@ai-company-os/task-engine";
import { mapWithConcurrency } from "@ai-company-os/task-engine";

export interface OrchestratorDeps {
  agents: AgentRegistryService;
  tasks: TaskEngine;
  maxConcurrent?: number;
}

export interface OrderInput {
  request: string;
  requestedBy?: string;
  idempotencyKey?: string;
  priority?: TaskPriority;
  /** Restrição opcional do proprietário: somente estes gerentes podem receber tarefas. */
  allowedManagers?: string[];
}

export interface OrderResult {
  orderId: string;
  status: "completed";
  report: string;
  verdict: "approved" | "rejected" | "unknown";
  tasks: Task[];
}

interface ManagerBranch {
  managerId: string;
  title: string;
  deliverable: string;
  managerTaskId: string;
  deliverableTaskId: string;
}

class Semaphore {
  private active = 0;
  private queue: Array<() => void> = [];

  constructor(private readonly max: number) {}

  async use<T>(fn: () => Promise<T>): Promise<T> {
    if (this.active >= this.max) {
      await new Promise<void>((resolve) => this.queue.push(resolve));
    }
    this.active += 1;
    try {
      return await fn();
    } finally {
      this.active -= 1;
      const next = this.queue.shift();
      if (next) next();
    }
  }
}

function truncate(text: string, max: number): string {
  if (text.length <= max) return text;
  return `${text.slice(0, max)}\n... [truncado: ${text.length - max} caracteres omitidos]`;
}

export function extractJson(text: string): Record<string, unknown> | null {
  if (!text) return null;
  let cleaned = text.trim();
  const fence = /```(?:json)?\s*([\s\S]*?)```/i.exec(cleaned);
  if (fence) cleaned = fence[1].trim();
  if (!cleaned.startsWith("{")) {
    const first = cleaned.indexOf("{");
    const last = cleaned.lastIndexOf("}");
    if (first >= 0 && last > first) cleaned = cleaned.slice(first, last + 1);
  }
  try {
    const parsed = JSON.parse(cleaned) as unknown;
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed as Record<string, unknown>;
    }
  } catch {
    // não é JSON
  }
  return null;
}

function envelopeResult(text: string): {
  result: string;
  json: Record<string, unknown> | null;
} {
  const json = extractJson(text);
  if (json && typeof json.result === "string" && json.result.trim()) {
    return { result: json.result.trim(), json };
  }
  return { result: text.trim(), json };
}

interface StepSuccess {
  ok: true;
  task: Task;
  text: string;
  json: Record<string, unknown> | null;
}
interface StepFailure {
  ok: false;
  task?: Task;
  error: Error;
}
type StepOutcome = StepSuccess | StepFailure;

interface DelegationPlan {
  index: number;
  title: string;
  description: string;
  objective: string;
  assigneeId: string;
  dependsOn: number[];
}

export class OrchestratorService {
  private readonly maxConcurrent: number;
  private readonly semaphore: Semaphore;

  constructor(private readonly deps: OrchestratorDeps) {
    this.maxConcurrent = Math.max(1, deps.maxConcurrent ?? 2);
    this.semaphore = new Semaphore(this.maxConcurrent);
  }

  private async message(
    taskId: string,
    from: string,
    to: string,
    type: TaskMessageType,
    content: string
  ): Promise<void> {
    try {
      await this.deps.tasks.postMessage(taskId, from, to, type, content);
    } catch {
      // mensagem é registro de comunicação; não interrompe o fluxo
    }
  }

  private async runStep(input: {
    parentId: string;
    agentId: string;
    title: string;
    description: string;
    objective?: string;
    expectedFormat?: string;
    priority?: TaskPriority;
    context?: string;
    maxAttempts?: number;
  }): Promise<StepOutcome> {
    const created = await this.deps.tasks.createSubtask(input.parentId, {
      title: input.title,
      description: input.description,
      objective: input.objective ?? input.title,
      expectedFormat: input.expectedFormat,
      agentId: input.agentId,
      priority: input.priority ?? "medium",
      maxAttempts: input.maxAttempts ?? 1,
    });
    if (!created.ok) return { ok: false, error: created.error };
    const task = created.value;

    const outcome = await this.semaphore.use(() =>
      this.deps.tasks.executeTask(task.id, {
        ...(input.context ? { context: input.context } : {}),
      })
    );
    const refreshed = (await this.deps.tasks.getTask(task.id)) ?? task;
    if (!outcome.ok) {
      return { ok: false, task: refreshed, error: outcome.error };
    }
    const text = refreshed.result ?? outcome.value.result ?? "";
    return { ok: true, task: refreshed, text, json: extractJson(text) };
  }

  async runOrder(input: OrderInput): Promise<Result<OrderResult, Error>> {
    const request = input.request?.trim();
    if (!request) return err(new Error("Solicitação do proprietário vazia"));
    const requestedBy = input.requestedBy ?? "owner";
    const priority: TaskPriority = input.priority ?? "high";

    const chief = await this.deps.agents.getAgent("chief-of-staff");
    if (!chief) {
      return err(
        new Error(
          "Chief of Staff não cadastrado. Execute o seed da hierarquia antes de processar ordens."
        )
      );
    }

    // Idempotência
    if (input.idempotencyKey) {
      const all = await this.deps.tasks.listTasks();
      const existing = all.find(
        (t) => t.parentId === null && t.idempotencyKey === input.idempotencyKey
      );
      if (existing) {
        if (existing.status === "completed") {
          const tasks = await this.deps.tasks.listTasksByRoot(existing.id);
          return ok({
            orderId: existing.id,
            status: "completed",
            report: existing.result ?? "",
            verdict: "unknown",
            tasks,
          });
        }
        return err(
          new Error(
            `Ordem já registrada com esta chave de idempotência (status: ${existing.status})`
          )
        );
      }
    }

    const rootCreated = await this.deps.tasks.createTask({
      title: `Ordem do proprietário: ${truncate(request, 120)}`,
      description: request,
      objective: request,
      expectedFormat: "Relatório final consolidado em Markdown",
      requestedBy,
      agentId: "chief-of-staff",
      priority,
      idempotencyKey: input.idempotencyKey ?? null,
      maxAttempts: 1,
    });
    if (!rootCreated.ok) return rootCreated;
    const root = rootCreated.value;

    const fail = async (
      message: string
    ): Promise<Result<OrderResult, Error>> => {
      await this.deps.tasks.setTaskStatus(root.id, "failed", message, "system");
      await this.message(root.id, "system", "chief-of-staff", "blocker", message);
      return err(new Error(message));
    };

    // 1. Chief interpreta a ordem e cria o plano (JSON)
    const allowedManagers = (input.allowedManagers ?? []).filter(Boolean);
    const managerRestriction =
      allowedManagers.length > 0
        ? `\nRestrição obrigatória do proprietário: use SOMENTE os gerentes: ${allowedManagers.join(", ")}.`
        : "";
    const planPrompt = `Solicitação do proprietário:\n${request}\n\nCrie um plano de execução delegando aos gerentes departamentais. Responda SOMENTE com JSON válido, sem texto fora do JSON, no formato:
{"summary":"resumo do objetivo","tasks":[{"title":"título da tarefa","description":"instruções detalhadas para o gerente","objective":"objetivo da tarefa","assigneeId":"research-manager|operations-manager|technology-manager|qa-audit-manager","priority":"low|medium|high|critical","expectedFormat":"formato esperado da entrega"}]}
Regras: use apenas gerentes cadastrados subordinados ao Chief; delegue o trabalho especializado; máximo 5 tarefas; use o menor número de frentes necessário (para pedidos de pesquisa/relatório, delegue ao research-manager); o QA & Audit Manager é acionado separadamente ao final (não o inclua aqui).${managerRestriction}`;

    const planStep = await this.runStep({
      parentId: root.id,
      agentId: "chief-of-staff",
      title: "Interpretar ordem e criar plano de delegação",
      description: planPrompt,
      objective: "Criar plano de execução delegando aos gerentes",
      expectedFormat: "JSON válido no formato especificado",
      priority: "high",
    });
    if (!planStep.ok) {
      return fail(`Falha no planejamento do Chief: ${planStep.error.message}`);
    }

    const planJson = planStep.json;
    const rawPlanTasks = planJson?.tasks;
    if (!Array.isArray(rawPlanTasks) || rawPlanTasks.length === 0) {
      return fail(
        "Plano do Chief inválido: era esperado JSON com lista 'tasks' não vazia"
      );
    }
    if (rawPlanTasks.length > 5) {
      return fail("Plano do Chief excede o limite de 5 tarefas departamentais");
    }

    const planSummary =
      typeof planJson?.summary === "string" ? planJson.summary : "";
    const planTasks: Array<{
      title: string;
      description: string;
      objective: string;
      assigneeId: string;
      priority: TaskPriority;
    }> = [];

    for (const raw of rawPlanTasks) {
      if (!raw || typeof raw !== "object") {
        return fail("Plano do Chief inválido: tarefa malformada");
      }
      const item = raw as Record<string, unknown>;
      const title = typeof item.title === "string" ? item.title.trim() : "";
      const assigneeId =
        typeof item.assigneeId === "string" ? item.assigneeId.trim() : "";
      if (!title || !assigneeId) {
        return fail(
          "Plano do Chief inválido: cada tarefa precisa de title e assigneeId"
        );
      }
      const manager = await this.deps.agents.getAgent(assigneeId);
      if (
        !manager ||
        manager.level !== 2 ||
        manager.reportsTo !== "chief-of-staff" ||
        manager.status === "DISABLED"
      ) {
        return fail(
          `Plano do Chief inválido: "${assigneeId}" não é um gerente subordinado ao Chief`
        );
      }
      if (allowedManagers.length > 0 && !allowedManagers.includes(assigneeId)) {
        return fail(
          `Plano do Chief viola restrição do proprietário: "${assigneeId}" não está entre os gerentes permitidos (${allowedManagers.join(", ")})`
        );
      }
      const taskPriority = ["low", "medium", "high", "critical"].includes(
        String(item.priority)
      )
        ? (item.priority as TaskPriority)
        : priority;
      planTasks.push({
        title,
        description:
          typeof item.description === "string" ? item.description.trim() : title,
        objective:
          typeof item.objective === "string" ? item.objective.trim() : title,
        assigneeId,
        priority: taskPriority,
      });
    }

    await this.message(
      root.id,
      "chief-of-staff",
      "chief-of-staff",
      "decision",
      `Plano aprovado pelo Chief: ${JSON.stringify(planTasks.map((t) => ({ title: t.title, assigneeId: t.assigneeId })))}`
    );

    // 2. Executa os gerentes (paralelo quando independentes, via semáforo global)
    const branches = await mapWithConcurrency(
      planTasks,
      this.maxConcurrent,
      async (
        planTask
      ): Promise<
        { ok: true; branch: ManagerBranch } | { ok: false; error: Error }
      > => {
        return this.executeManagerBranch(root, request, planSummary, planTask);
      }
    );

    const completedBranches: ManagerBranch[] = [];
    for (const outcome of branches) {
      if (!outcome.ok) {
        return fail(outcome.error.message);
      }
      completedBranches.push(outcome.branch);
    }

    const deliverablesSummary = completedBranches
      .map(
        (b) =>
          `### ${b.title} (${b.managerId})\n${truncate(b.deliverable, 6000)}`
      )
      .join("\n\n");

    // 3. QA & Audit Manager revisa as entregas
    const qaPrompt = `Revise as entregas consolidadas para a solicitação do proprietário.\nSolicitação:\n${truncate(request, 4000)}\n\nEntregas dos departamentos:\n${truncate(deliverablesSummary, 18000)}\n\nAvalie aderência ao pedido, qualidade das evidências, consistência e riscos. Responda SOMENTE com JSON válido: {"verdict":"approved"|"rejected","result":"<parecer completo em Markdown>"}.`;

    const qaStep = await this.runStep({
      parentId: root.id,
      agentId: "qa-audit-manager",
      title: "Revisão de qualidade da entrega consolidada",
      description: qaPrompt,
      objective: "Auditar as entregas dos departamentos",
      expectedFormat: "JSON válido com verdict e result",
      priority: "high",
    });
    if (!qaStep.ok) {
      return fail(`Falha na revisão do QA: ${qaStep.error.message}`);
    }
    const qaJson = qaStep.json;
    const verdict: "approved" | "rejected" | "unknown" =
      qaJson?.verdict === "approved"
        ? "approved"
        : qaJson?.verdict === "rejected"
          ? "rejected"
          : "unknown";
    const qaResultText =
      typeof qaJson?.result === "string" && qaJson.result.trim()
        ? qaJson.result.trim()
        : qaStep.text;

    await this.message(
      qaStep.task.id,
      "qa-audit-manager",
      "chief-of-staff",
      "review_request",
      `Parecer de QA (${verdict}): ${truncate(qaResultText, 800)}`
    );

    // 4. Chief consolida o relatório final ao proprietário
    const finalPrompt = `Solicitação original do proprietário:\n${truncate(request, 4000)}\n\nEntregas consolidadas dos departamentos:\n${truncate(deliverablesSummary, 18000)}\n\nParecer do QA & Audit Manager (verdict=${verdict}):\n${truncate(qaResultText, 6000)}\n\nApresente o relatório final consolidado ao proprietário em Markdown, em português brasileiro, incorporando as ressalvas do QA quando pertinentes e deixando claro que dados de pesquisa devem citar fontes quando disponíveis. Responda SOMENTE com JSON válido: {"result":"<relatório final em Markdown>"}.`;

    const finalStep = await this.runStep({
      parentId: root.id,
      agentId: "chief-of-staff",
      title: "Consolidar relatório final da ordem",
      description: finalPrompt,
      objective: request,
      expectedFormat: "JSON válido com campo result contendo o relatório final",
      priority: "high",
    });
    if (!finalStep.ok) {
      return fail(`Falha na consolidação final do Chief: ${finalStep.error.message}`);
    }
    const finalReport = envelopeResult(finalStep.text).result;
    if (!finalReport.trim()) {
      return fail("Relatório final vazio");
    }

    // Evidências agregadas das execuções
    const rootTasksBeforeFinalize =
      await this.deps.tasks.listTasksByRoot(root.id);
    const evidence = [];
    for (const task of rootTasksBeforeFinalize) {
      const executions = await this.deps.tasks.listExecutions(task.id);
      for (const execution of executions) {
        if (execution.evidence?.length) evidence.push(...execution.evidence);
      }
    }

    const finalized = await this.deps.tasks.finalizeTask(
      root.id,
      finalReport,
      evidence.slice(0, 200)
    );
    if (!finalized.ok) return finalized;

    await this.message(
      root.id,
      "chief-of-staff",
      requestedBy,
      "result",
      "Relatório final consolidado entregue ao proprietário."
    );

    const tasks = await this.deps.tasks.listTasksByRoot(root.id);
    return ok({
      orderId: root.id,
      status: "completed",
      report: finalReport,
      verdict,
      tasks,
    });
  }

  private async executeManagerBranch(
    root: Task,
    request: string,
    planSummary: string,
    planTask: {
      title: string;
      description: string;
      objective: string;
      assigneeId: string;
      priority: TaskPriority;
    }
  ): Promise<
    { ok: true; branch: ManagerBranch } | { ok: false; error: Error }
  > {
    const managerId = planTask.assigneeId;
    const manager: Agent | undefined = await this.deps.agents.getAgent(managerId);
    if (!manager) {
      return { ok: false, error: new Error(`Gerente não encontrado: ${managerId}`) };
    }

    const subordinates = (await this.deps.agents.listAgents())
      .filter((a) => a.reportsTo === managerId && a.status !== "DISABLED")
      .map((a) => a.id);

    const managerDesc = `Ordem do proprietário:\n${truncate(request, 4000)}\n\nResumo do plano do Chief:\n${planSummary}\n\nSua tarefa departamental:\nTítulo: ${planTask.title}\nDescrição: ${planTask.description}\nObjetivo: ${planTask.objective}\n\nSiga as restrições explícitas da ordem do proprietário e, se ela especificar quais subtarefas criar, siga exatamente.\n\nSubordinados diretos que você pode acionar: ${
      subordinates.length ? subordinates.join(", ") : "(nenhum)"
    }.\n\nVocê deve delegar subtarefas aos especialistas quando isso fizer sentido e depois consolidar as entregas. Responda SOMENTE com JSON válido, sem texto fora do JSON:\n{"delegations":[{"title":"...","description":"...","objective":"...","assigneeId":"<subordinado>","dependsOn":[índices numéricos de delegações anteriores]}],"result":null}\nOU, se não precisar delegar: {"delegations":[],"result":"<entrega completa em Markdown>"}.\nRegras: use apenas subordinados diretos listados; máximo 4 delegações; dependsOn usa índices 0-based apenas de itens anteriores (sem ciclos).`;

    const mgrStep = await this.runStep({
      parentId: root.id,
      agentId: managerId,
      title: planTask.title,
      description: managerDesc,
      objective: planTask.objective,
      expectedFormat: "JSON válido conforme especificado",
      priority: planTask.priority,
    });
    if (!mgrStep.ok) {
      return {
        ok: false,
        error: new Error(
          `Falha na tarefa do gerente ${managerId}: ${mgrStep.error.message}`
        ),
      };
    }

    const mgrJson = mgrStep.json;
    const rawDelegations = Array.isArray(mgrJson?.delegations)
      ? mgrJson.delegations
      : [];
    const directResult =
      typeof mgrJson?.result === "string" ? mgrJson.result.trim() : "";

    if (rawDelegations.length === 0) {
      const deliverable = directResult || mgrStep.text.trim();
      await this.message(
        mgrStep.task.id,
        managerId,
        "chief-of-staff",
        "result",
        `Entrega do departamento: ${truncate(deliverable, 600)}`
      );
      return {
        ok: true,
        branch: {
          managerId,
          title: planTask.title,
          deliverable,
          managerTaskId: mgrStep.task.id,
          deliverableTaskId: mgrStep.task.id,
        },
      };
    }

    if (rawDelegations.length > 4) {
      return {
        ok: false,
        error: new Error(
          `Gerente ${managerId} excedeu o limite de 4 delegações`
        ),
      };
    }

    const delegationPlans: DelegationPlan[] = [];
    for (let index = 0; index < rawDelegations.length; index += 1) {
      const raw = rawDelegations[index];
      if (!raw || typeof raw !== "object") {
        return {
          ok: false,
          error: new Error(`Delegação #${index} malformada do gerente ${managerId}`),
        };
      }
      const item = raw as Record<string, unknown>;
      const title = typeof item.title === "string" ? item.title.trim() : "";
      const assigneeId =
        typeof item.assigneeId === "string" ? item.assigneeId.trim() : "";
      if (!title || !assigneeId) {
        return {
          ok: false,
          error: new Error(
            `Delegação #${index} do gerente ${managerId} sem title/assigneeId`
          ),
        };
      }
      const assignee = await this.deps.agents.getAgent(assigneeId);
      if (!assignee || assignee.reportsTo !== managerId || assignee.status === "DISABLED") {
        const reason =
          assignee && assignee.status === "DISABLED"
            ? `agente ${assigneeId} está desativado`
            : `"${assigneeId}" não é subordinado direto de ${managerId}`;
        return {
          ok: false,
          error: new Error(`Delegação não autorizada: ${reason}`),
        };
      }
      const dependsOn = Array.isArray(item.dependsOn)
        ? item.dependsOn
            .map((v) => Number(v))
            .filter(
              (v) =>
                Number.isInteger(v) && v >= 0 && v < index && v < rawDelegations.length
            )
        : [];
      delegationPlans.push({
        index,
        title,
        description:
          typeof item.description === "string" ? item.description.trim() : title,
        objective:
          typeof item.objective === "string" ? item.objective.trim() : title,
        assigneeId,
        dependsOn,
      });
    }

    // Cria subtarefas dos especialistas
    const subtasks: Array<{
      plan: DelegationPlan;
      task: Task;
    }> = [];
    for (const plan of delegationPlans) {
      const created = await this.deps.tasks.createSubtask(mgrStep.task.id, {
        title: plan.title,
        description: plan.description,
        objective: plan.objective,
        expectedFormat:
          "Entrega em Markdown, em português brasileiro, com fontes/evidências quando aplicável",
        agentId: plan.assigneeId,
        priority: planTask.priority,
        requestedBy: managerId,
        maxAttempts: 1,
      });
      if (!created.ok) {
        return {
          ok: false,
          error: new Error(
            `Falha ao criar subtarefa para ${plan.assigneeId}: ${created.error.message}`
          ),
        };
      }
      subtasks.push({ plan, task: created.value });
      if (plan.dependsOn.length > 0) {
        const depTaskIds = plan.dependsOn
          .map((depIndex) =>
            subtasks.find((s) => s.plan.index === depIndex)?.task.id
          )
          .filter((depId): depId is string => typeof depId === "string");
        if (depTaskIds.length > 0) {
          const depResult = await this.deps.tasks.setDependencies(
            created.value.id,
            depTaskIds,
            managerId
          );
          if (!depResult.ok) {
            return {
              ok: false,
              error: new Error(
                `Falha ao registrar dependências da delegação ${plan.title}: ${depResult.error.message}`
              ),
            };
          }
        }
      }
      await this.message(
        mgrStep.task.id,
        managerId,
        plan.assigneeId,
        "info_request",
        `Delegação: ${plan.title} — ${truncate(plan.description, 400)}`
      );
    }

    // Executa especialistas respeitando dependências (ondas)
    const completed = new Set<number>();
    const results = new Map<number, string>();

    while (completed.size < subtasks.length) {
      const ready = subtasks.filter(
        (s) =>
          !completed.has(s.plan.index) &&
          s.plan.dependsOn.every((dep) => completed.has(dep))
      );
      if (ready.length === 0) {
        return {
          ok: false,
          error: new Error(
            `Dependências cíclicas ou inválidas nas delegações do gerente ${managerId}`
          ),
        };
      }

      const outcomes = await mapWithConcurrency(
        ready,
        this.maxConcurrent,
        async (sub) => {
          const depContext = sub.plan.dependsOn
            .map(
              (dep) =>
                `Resultado da delegação #${dep} (${delegationPlans[dep].title}):\n${truncate(
                  results.get(dep) ?? "",
                  4000
                )}`
            )
            .join("\n\n");
          const context = `Solicitação original:\n${truncate(request, 3000)}\n\n${
            depContext || "Sem dependências anteriores."
          }`;
          const exec = await this.semaphore.use(() =>
            this.deps.tasks.executeTask(sub.task.id, { context })
          );
          const refreshed =
            (await this.deps.tasks.getTask(sub.task.id)) ?? sub.task;
          if (!exec.ok) {
            return {
              ok: false as const,
              index: sub.plan.index,
              assigneeId: sub.plan.assigneeId,
              error: exec.error,
            };
          }
          const text = refreshed.result ?? exec.value.result ?? "";
          await this.message(
            sub.task.id,
            sub.plan.assigneeId,
            managerId,
            "result",
            `Entrega concluída (${sub.plan.title}): ${truncate(text, 600)}`
          );
          return { ok: true as const, index: sub.plan.index, text };
        }
      );

      for (const outcome of outcomes) {
        if (!outcome.ok) {
          return {
            ok: false,
            error: new Error(
              `Falha na delegação para ${outcome.assigneeId}: ${outcome.error.message}`
            ),
          };
        }
        completed.add(outcome.index);
        results.set(outcome.index, outcome.text);
      }
    }

    // Consolidação pelo gerente
    const specialistSummary = subtasks
      .map(
        (s) =>
          `### ${s.plan.title} (${s.plan.assigneeId})\n${truncate(
            results.get(s.plan.index) ?? "",
            5000
          )}`
      )
      .join("\n\n");

    const consolidationDesc =
      'Consolide as entregas dos especialistas em uma entrega final para o Chief of Staff, mantendo as evidências e apontando limitações/incertezas. Responda SOMENTE com JSON válido, sem texto fora do JSON: {"result":"<entrega final em Markdown>"}.';

    const consolidationContext = `Solicitação original:\n${truncate(request, 4000)}\n\nResultados dos especialistas:\n${truncate(specialistSummary, 16000)}`;

    const consolidation = await this.runStep({
      parentId: mgrStep.task.id,
      agentId: managerId,
      title: `Consolidar entrega: ${planTask.title}`,
      description: consolidationDesc,
      objective: planTask.objective,
      expectedFormat: "JSON válido com campo result",
      priority: planTask.priority,
      context: consolidationContext,
    });
    if (!consolidation.ok) {
      return {
        ok: false,
        error: new Error(
          `Falha na consolidação do gerente ${managerId}: ${consolidation.error.message}`
        ),
      };
    }

    const deliverable = envelopeResult(consolidation.text).result || consolidation.text;
    await this.message(
      consolidation.task.id,
      managerId,
      "chief-of-staff",
      "result",
      `Entrega consolidada: ${truncate(deliverable, 700)}`
    );

    return {
      ok: true,
      branch: {
        managerId,
        title: planTask.title,
        deliverable,
        managerTaskId: mgrStep.task.id,
        deliverableTaskId: consolidation.task.id,
      },
    };
  }
}
