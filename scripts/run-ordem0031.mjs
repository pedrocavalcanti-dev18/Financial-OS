#!/usr/bin/env node
/**
 * Ordem 003.1 — validação do fluxo real de delegação.
 *
 * Uso:
 *   node scripts/run-ordem0031.mjs --simulated [--evidence docs/evidence/ordem0031-sim.json]
 *   node scripts/run-ordem0031.mjs --real      [--evidence docs/evidence/ordem0031-real.json]
 *
 * Requer build prévio (npm run build:all).
 * SIMULADO usa adaptador fake explícito; REAL usa Command Code CLI + DeepSeek V4.1 Flash.
 */

import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import { writeFileSync, mkdirSync } from "node:fs";

const __dirname = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(__dirname, "..");

const ORDER_0031 =
  "Pesquise as principais tendências de inteligência artificial nas empresas. " +
  "Instruções obrigatórias: (1) delegue exclusivamente ao research-manager; " +
  "(2) o research-manager deve criar exatamente duas subtarefas: 'Pesquisa das tendências' " +
  "para o web-researcher e 'Verificação das informações' para o fact-checker, " +
  "sendo a segunda dependente da primeira.";

const args = process.argv.slice(2);
const isReal = args.includes("--real");
const evidenceIndex = args.indexOf("--evidence");
const evidencePath =
  evidenceIndex >= 0 && args[evidenceIndex + 1]
    ? resolve(repoRoot, args[evidenceIndex + 1])
    : null;

const { createContainer } = (await import("../apps/api/dist/services/container.js")).default ?? {};

let adapterOverride;
let modeLabel;
let adapterName;
let modelShown;

if (isReal) {
  modeLabel = "EXECUÇÃO REAL (Command Code CLI + deepseek/deepseek-v4.1-flash)";
} else {
  modeLabel = "SIMULAÇÃO (adaptador fake roteirizado — NÃO é execução real)";
  const { createScriptedAdapter } = await import("../tests/helpers/scripted-adapter.mjs");
  const scripted = createScriptedAdapter({ delayMs: 2 });
  adapterOverride = scripted.adapter;
}

const container = createContainer({
  persistence: "memory",
  jwtSecret: "ordem0031-secret-0123456789abcdef",
  jwtExpiresIn: "1h",
  opencodeTimeoutMs: 120000,
  executionAdapter: "command-code",
  ...(isReal
    ? {
        commandCode: {
          model: "deepseek/deepseek-v4.1-flash",
          effort: "low",
          timeoutMs: 300000,
          cwd: repoRoot,
        },
      }
    : { adapter: adapterOverride }),
  maxConcurrent: 2,
});

const describe = container.adapter.describe?.();
adapterName = container.adapter.name;
modelShown = describe?.model ?? "(n/d)";

console.log("========================================================================");
console.log(`ORDEM 003.1 — MODO: ${modeLabel}`);
console.log(`Adaptador: ${adapterName} | Modelo: ${modelShown} | disponível: ${describe?.available ?? "(n/d)"}`);
if (describe?.command) console.log(`Comando: ${describe.command}`);
console.log("========================================================================");

if (isReal && describe && describe.available === false) {
  console.error(`CLI real indisponível: ${describe.detail ?? "não encontrado"}`);
  await container.close();
  process.exit(1);
}

function trunc(text, max = 300) {
  if (!text) return "";
  const clean = String(text).replace(/\s+/g, " ").trim();
  return clean.length > max ? `${clean.slice(0, max)}…` : clean;
}

try {
  const seeded = await container.agentRegistry.seedDefaultAgents();
  console.log(`Seed idempotente: ${seeded.length} agentes criados (preservando IDs/definições)`);
  const beforeAgents = await container.agentRegistry.listAgents();
  const beforeStatus = Object.fromEntries(
    ["web-researcher", "fact-checker", "research-manager", "qa-audit-manager", "chief-of-staff"].map(
      (id) => [id, beforeAgents.find((a) => a.id === id)?.status ?? "?"]
    )
  );
  console.log("Status antes da ordem:", JSON.stringify(beforeStatus));

  const started = Date.now();
  const result = await container.orchestrator.runOrder({
    request: ORDER_0031,
    requestedBy: "proprietário (owner)",
    priority: "high",
    idempotencyKey: `ordem-0031-${isReal ? "real" : "sim"}`,
    allowedManagers: ["research-manager"],
  });
  const elapsed = Date.now() - started;

  if (!result.ok) {
    console.error(`\nFALHA (${elapsed}ms): ${result.error.message}`);
    process.exitCode = 1;
  } else {
    const order = result.value;
    const afterAgents = await container.agentRegistry.listAgents();
    const afterStatus = Object.fromEntries(
      ["web-researcher", "fact-checker", "research-manager", "qa-audit-manager", "chief-of-staff"].map(
        (id) => [id, afterAgents.find((a) => a.id === id)?.status ?? "?"]
      )
    );

    console.log(
      `\nCONCLUÍDO em ${elapsed}ms | ordem=${order.orderId} | QA=${order.verdict} | tarefas=${order.tasks.length}`
    );
    console.log("Status após a ordem:", JSON.stringify(afterStatus));

    const steps = [];
    const sorted = [...order.tasks].sort(
      (a, b) => a.depth - b.depth || a.createdAt.localeCompare(b.createdAt)
    );

    console.log("\n--- ETAPAS / EXECUÇÕES (registros persistidos) ---");
    for (const t of sorted) {
      const executions = await container.taskEngine.listExecutions(t.id);
      const history = await container.taskEngine.listHistory(t.id);
      const messages = await container.taskEngine.listMessages(t.id);

      steps.push({
        taskId: t.id,
        title: t.title,
        agentId: t.agentId,
        requestedBy: t.requestedBy,
        status: t.status,
        priority: t.priority,
        depth: t.depth,
        parentId: t.parentId,
        rootId: t.rootId,
        dependencies: t.dependencies,
        attempts: t.attempts,
        maxAttempts: t.maxAttempts,
        result: t.result ?? null,
        error: t.error ?? null,
        evidence: t.evidence ?? [],
        executions: executions.map((e) => ({
          executionId: e.id,
          taskId: e.taskId,
          agentId: e.agentId,
          requestedBy: e.requestedBy,
          startedAt: e.startedAt,
          completedAt: e.completedAt ?? null,
          status: e.status,
          adapter: e.adapter ?? null,
          sessionId: e.sessionId ?? null,
          durationMs: e.durationMs ?? null,
          stopReason: e.stopReason ?? null,
          subtype: e.subtype ?? null,
          result: e.result ?? null,
          error: e.error ?? null,
          evidence: e.evidence ?? [],
        })),
        history: history.map((h) => ({ event: h.event, actor: h.actor, createdAt: h.createdAt })),
        messages: messages.map((m) => ({
          type: m.type,
          from: m.fromAgentId,
          to: m.toAgentId,
          content: trunc(m.content, 200),
          createdAt: m.createdAt,
        })),
      });

      const pad = "  ".repeat(Math.min(t.depth, 4));
      console.log(
        `${pad}- [${t.id}] "${trunc(t.title, 90)}" | responsável=${t.agentId} | solicitante=${t.requestedBy} | depth=${t.depth} | status=${t.status}`
      );
      if (t.parentId) console.log(`${pad}  parent=${t.parentId} deps=[${t.dependencies.join(",")}]`);
      if (t.error) console.log(`${pad}  ERRO: ${trunc(t.error, 200)}`);
      for (const e of executions) {
        console.log(
          `${pad}  exec=${e.id} | task=${e.taskId} | resp=${e.agentId} | solicitante=${e.requestedBy} | ${e.startedAt} → ${e.completedAt ?? "—"} | status=${e.status} | adapter=${e.adapter ?? "—"} | ${e.durationMs ?? "—"}ms | sessão=${e.sessionId ?? "—"}`
        );
        if (e.error) console.log(`${pad}    erro_exec=${trunc(e.error, 200)}`);
        if (e.result) console.log(`${pad}    resultado=${trunc(e.result, 220)}`);
        console.log(
          `${pad}    evidências=${e.evidence.length ? e.evidence.map((x) => x.toolName ?? x.type).join(",") : "—"}`
        );
      }
      console.log(
        `${pad}  histórico=${history.map((h) => h.event).join(">")} | mensagens=${messages.map((m) => m.type).join(",") || "—"}`
      );
    }

    // Validação do cenário exato (sem depender do texto literal dos títulos)
    const managerTasks = sorted.filter(
      (t) => t.agentId === "research-manager" && t.depth === 1
    );
    const managerTask = managerTasks[0];
    const webTask = sorted.find((t) => t.agentId === "web-researcher");
    const factTask = sorted.find((t) => t.agentId === "fact-checker");
    const managerTaskId = managerTask?.id;
    const consolidation = sorted.find(
      (t) =>
        t.agentId === "research-manager" &&
        t.parentId === managerTaskId &&
        t.depth === 2
    );
    const qaTask = sorted.find((t) => t.agentId === "qa-audit-manager");
    const finalTask = sorted.find(
      (t) => t.agentId === "chief-of-staff" && t.title.startsWith("Consolidar relatório final")
    );
    const managerSpecialistTasks = sorted.filter(
      (t) =>
        managerTaskId &&
        t.parentId === managerTaskId &&
        t.agentId !== "research-manager" &&
        t.depth === 2
    );

    const checks = {
      chiefPlan: sorted.some(
        (t) => t.agentId === "chief-of-staff" && t.title.startsWith("Interpretar ordem")
      ),
      researchManagerTask: Boolean(managerTask),
      webResearcher: Boolean(webTask && webTask.depth === 2 && webTask.parentId === managerTaskId),
      factChecker: Boolean(factTask && factTask.depth === 2 && factTask.parentId === managerTaskId),
      factDependsOnWeb: Boolean(factTask && webTask && factTask.dependencies.includes(webTask.id)),
      exactlyTwoSpecialistDelegations: Boolean(
        managerSpecialistTasks.length === 2 &&
          managerSpecialistTasks.some((t) => t.agentId === "web-researcher") &&
          managerSpecialistTasks.some((t) => t.agentId === "fact-checker")
      ),
      requestedByManager: Boolean(
        webTask?.requestedBy === "research-manager" &&
          factTask?.requestedBy === "research-manager" &&
          consolidation?.requestedBy === "research-manager"
      ),
      consolidation: Boolean(consolidation),
      qaReview: Boolean(qaTask),
      chiefFinal: Boolean(finalTask),
      allExecutionsHaveRequesterAndTimestamps: steps.every((s) =>
        s.executions.every(
          (e) => e.requestedBy && e.startedAt && (e.status === "running" || e.completedAt)
        )
      ),
    };

    console.log("\n--- VALIDAÇÃO DO CENÁRIO 003.1 ---");
    for (const [key, ok] of Object.entries(checks)) {
      console.log(`  ${ok ? "OK " : "NAO"} ${key}`);
    }
    const exact = Object.values(checks).every(Boolean);
    console.log(`CENÁRIO 003.1 EXATO: ${exact ? "SIM" : "NÃO"}`);

    if (evidencePath) {
      mkdirSync(dirname(evidencePath), { recursive: true });
      writeFileSync(
        evidencePath,
        JSON.stringify(
          {
            mode: isReal ? "real" : "simulated",
            modeLabel,
            generatedAt: new Date().toISOString(),
            adapter: adapterName,
            model: modelShown,
            elapsedMs: elapsed,
            statusBefore: beforeStatus,
            statusAfter: afterStatus,
            scenarioChecks: checks,
            scenarioExact: exact,
            order: {
              orderId: order.orderId,
              status: order.status,
              verdict: order.verdict,
              report: order.report,
            },
            steps,
          },
          null,
          2
        )
      );
      console.log(`Evidência JSON salva em: ${evidencePath}`);
    }

    console.log("\n--- RELATÓRIO FINAL ---\n");
    console.log(order.report);
    console.log("\n========================================================================");
    console.log(`FIM — MODO: ${modeLabel}`);
  }
} catch (error) {
  console.error("ERRO INESPERADO:", error);
  process.exitCode = 1;
} finally {
  await container.close().catch(() => undefined);
}
