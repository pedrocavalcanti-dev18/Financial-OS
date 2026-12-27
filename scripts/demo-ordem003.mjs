#!/usr/bin/env node
/**
 * Demonstração reproduzível da Ordem 003.
 *
 * Uso:
 *   node scripts/demo-ordem003.mjs --simulated   (padrão: adaptador fake, SIMULAÇÃO)
 *   node scripts/demo-ordem003.mjs --real        (Command Code CLI real + DeepSeek V4.1 Flash)
 *
 * Requer build prévio (npm run build:all).
 */

import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const __dirname = dirname(fileURLToPath(import.meta.url));
const repoRoot = resolve(__dirname, "..");

const DEMO_REQUEST =
  "Pesquise as principais tendências de inteligência artificial para empresas e prepare um relatório.";

function loadCjsDefault(mod) {
  return mod.default ?? mod;
}

const isReal = process.argv.includes("--real");

const { createContainer } = loadCjsDefault(
  await import("../apps/api/dist/services/container.js")
);

let adapterOverride;
let modeLabel;

if (isReal) {
  modeLabel = "EXECUÇÃO REAL (Command Code CLI + deepseek/deepseek-v4.1-flash)";
  adapterOverride = undefined;
} else {
  modeLabel = "SIMULAÇÃO (adaptador fake roteirizado — NÃO é execução real)";
  const { createScriptedAdapter } = await import("../tests/helpers/scripted-adapter.mjs");
  adapterOverride = createScriptedAdapter({ delayMs: 5 }).adapter;
}

const container = createContainer({
  persistence: "memory",
  jwtSecret: "demo-secret-0123456789abcdef",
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
console.log("================================================================");
console.log(`MODO: ${modeLabel}`);
console.log(`Adaptador: ${container.adapter.name}`);
console.log(
  `Modelo: ${describe?.model ?? "(n/a)"} | disponível: ${describe?.available ?? "(n/a)"}`
);
if (describe?.command) console.log(`Comando: ${describe.command}`);
console.log("================================================================");

if (isReal && describe && describe.available === false) {
  console.error(`CLI real indisponível: ${describe.detail ?? "não encontrado"}`);
  await container.close();
  process.exit(1);
}

try {
  const seeded = await container.agentRegistry.seedDefaultAgents();
  console.log(`Agentes seed criados: ${seeded.length}`);
  console.log(`ORDEM: "${DEMO_REQUEST}"`);
  const started = Date.now();
  const result = await container.orchestrator.runOrder({
    request: DEMO_REQUEST,
    requestedBy: "proprietário (owner)",
    priority: "high",
    idempotencyKey: `demo-${ModeKey()}`,
  });
  const elapsed = Date.now() - started;

  if (!result.ok) {
    console.error(`\nFALHA (${elapsed}ms): ${result.error.message}`);
    process.exitCode = 1;
  } else {
    const order = result.value;
    console.log(`\nCONCLUÍDO em ${elapsed}ms | ordem=${order.orderId} | QA=${order.verdict}`);
    console.log("\n--- Tarefas / Delegações ---");
    for (const t of order.tasks) {
      const indent = "  ".repeat(Math.min(t.depth, 4));
      console.log(
        `${indent}- [depth ${t.depth}] ${t.agentId ?? "—"} | ${t.status} | ${t.title} (${t.id})`
      );
    }
    const messages = [];
    for (const t of order.tasks) {
      const list = await container.taskEngine.listMessages(t.id);
      messages.push(...list);
    }
    const types = [...new Set(messages.map((m) => m.type))].join(", ");
    console.log(`\nMensagens registradas: ${messages.length} (${types})`);
    console.log("\n--- RELATÓRIO FINAL ---\n");
    console.log(order.report);
    console.log("\n================================================================");
    console.log(`FIM — MODO: ${modeLabel}`);
  }
} catch (error) {
  console.error("ERRO INESPERADO:", error);
  process.exitCode = 1;
} finally {
  await container.close().catch(() => undefined);
}

function ModeKey() {
  return isReal ? "real" : "simulated";
}
