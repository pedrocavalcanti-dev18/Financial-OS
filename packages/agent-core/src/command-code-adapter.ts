/**
 * @ai-company-os/agent-core/command-code-adapter
 * Adaptador real para o Command Code CLI (modo headless documentado).
 *
 * Contrato usado (documentação oficial embarcada, reference/headless.md):
 *   cmd/cmdc -p --output-format json --model <id> --max-turns <n> --effort <level>
 *            [--resume <sessionId>] --skip-onboarding --no-auto-update
 *   prompt enviado via stdin; stdout = NDJSON (frames "event" + linha final "result").
 *
 * Segurança: NUNCA usa --yolo, --tools-all ou --dangerously-skip-permissions.
 * Em headless o CLI bloqueia escrita/edição/shell por padrão.
 */

import { spawn, type ChildProcess } from "node:child_process";
import { existsSync, readdirSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { delimiter, join } from "node:path";
import { randomUUID } from "node:crypto";
import { ok, err, type Result } from "@ai-company-os/shared";
import type {
  AgentExecutionAdapter,
  AgentExecutionEvidence,
  AgentExecutionRequest,
  AgentExecutionResult,
} from "./types.js";
import { buildStructuredPrompt } from "./prompt.js";

export const DEFAULT_COMMAND_CODE_MODEL = "deepseek/deepseek-v4.1-flash";
const VALID_EFFORTS = new Set(["off", "low", "medium", "high", "max"]);
const MODEL_RE = /^[a-zA-Z0-9][a-zA-Z0-9._/@:-]{0,120}$/;
const SESSION_RE = /^[a-zA-Z0-9_-]{6,120}$/;

const EXIT_CODES: Record<number, string> = {
  0: "EXIT_SUCCESS",
  1: "EXIT_ERROR",
  3: "EXIT_AUTH_ERROR",
  4: "EXIT_PERMISSION_DENIED",
  5: "EXIT_RATE_LIMITED",
  6: "EXIT_CONNECTION_ERROR",
  7: "EXIT_SERVER_ERROR",
  8: "EXIT_MAX_TURNS_REACHED",
  9: "EXIT_NO_RESPONSE",
  10: "EXIT_INSUFFICIENT_CREDITS",
  130: "EXIT_INTERRUPTED",
};

export interface CommandCodeAdapterOptions {
  /** Executável (ex.: node) ou CLI. */
  bin?: string;
  /** Args fixos antes dos flags do CLI (ex.: [caminhoDoIndexMjs] quando bin=node). */
  baseArgs?: string[];
  model?: string;
  effort?: string;
  maxTurns?: number;
  timeoutMs?: number;
  cwd?: string;
  skipOnboarding?: boolean;
  noAutoUpdate?: boolean;
}

interface ResolvedCli {
  bin: string;
  baseArgs: string[];
  useCmdShell: boolean;
  available: boolean;
  display: string;
  detail?: string;
}

interface ActiveExecution {
  child: ChildProcess;
  cancel: () => void;
}

function isWindows(): boolean {
  return process.platform === "win32";
}

function searchPath(names: string[]): string | null {
  const pathValue = process.env.PATH ?? "";
  const dirs = pathValue.split(delimiter).filter(Boolean);
  const exts = isWindows()
    ? (process.env.PATHEXT ?? ".COM;.EXE;.BAT;.CMD")
        .split(";")
        .filter(Boolean)
        .map((e) => e.toLowerCase())
    : [""];

  for (const dir of dirs) {
    for (const name of names) {
      const hasExt = /\.[a-z0-9]+$/i.test(name);
      const candidates = hasExt
        ? [name]
        : isWindows()
          ? exts.filter((e) => e !== ".ps1").map((e) => `${name}${e}`)
          : [name];
      for (const candidate of candidates) {
        const full = join(dir, candidate);
        try {
          if (existsSync(full) && statSync(full).isFile()) return full;
        } catch {
          // continua procura
        }
      }
    }
  }
  return null;
}

function findNpxCommandCodeEntry(): string | null {
  const cacheRoot = isWindows()
    ? join(process.env.LOCALAPPDATA ?? join(homedir(), "AppData", "Local"), "npm-cache", "_npx")
    : join(homedir(), ".npm", "_npx");
  if (!existsSync(cacheRoot)) return null;

  const entries: Array<{ file: string; mtime: number }> = [];
  try {
    for (const dir of readdirSync(cacheRoot)) {
      const file = join(
        cacheRoot,
        dir,
        "node_modules",
        "command-code",
        "dist",
        "index.mjs"
      );
      try {
        if (existsSync(file)) {
          entries.push({ file, mtime: statSync(file).mtimeMs });
        }
      } catch {
        // ignora entrada inválida
      }
    }
  } catch {
    return null;
  }
  entries.sort((a, b) => b.mtime - a.mtime);
  return entries[0]?.file ?? null;
}

export function resolveCommandCodeCli(
  options: CommandCodeAdapterOptions = {}
): ResolvedCli {
  const explicitBin =
    options.bin ?? (process.env.COMMAND_CODE_BIN || undefined);
  if (explicitBin) {
    return {
      bin: explicitBin,
      baseArgs: options.baseArgs ?? [],
      useCmdShell: isWindows() && /\.(cmd|bat)$/i.test(explicitBin),
      available: true,
      display: [explicitBin, ...(options.baseArgs ?? [])].join(" "),
    };
  }

  const cliPath = process.env.COMMAND_CODE_CLI_PATH;
  if (cliPath && existsSync(cliPath)) {
    return {
      bin: process.execPath,
      baseArgs: [cliPath],
      useCmdShell: false,
      available: true,
      display: `node ${cliPath}`,
      detail: "COMMAND_CODE_CLI_PATH",
    };
  }

  const fromPath = searchPath(
    isWindows() ? ["cmdc", "command-code"] : ["cmd", "command-code"]
  );
  if (fromPath) {
    return {
      bin: fromPath,
      baseArgs: [],
      useCmdShell: isWindows() && /\.(cmd|bat)$/i.test(fromPath),
      available: true,
      display: fromPath,
      detail: "PATH",
    };
  }

  const npxEntry = findNpxCommandCodeEntry();
  if (npxEntry) {
    return {
      bin: process.execPath,
      baseArgs: [npxEntry],
      useCmdShell: false,
      available: true,
      display: `node ${npxEntry}`,
      detail: "npx cache (command-code)",
    };
  }

  return {
    bin: isWindows() ? "cmdc" : "cmd",
    baseArgs: [],
    useCmdShell: isWindows(),
    available: false,
    display: isWindows() ? "cmdc" : "cmd",
    detail:
      "CLI Command Code não encontrado. Instale o CLI oficial ou defina COMMAND_CODE_BIN / COMMAND_CODE_CLI_PATH.",
  };
}

function quoteWinArg(value: string): string {
  if (value.length === 0) return '""';
  if (!/[\s"&|<>^]/.test(value)) return value;
  return `"${value.replace(/(\\*)"/g, '$1$1\\"').replace(/(\\+)$/g, "$1$1")}"`;
}

function killTree(child: ChildProcess): void {
  if (!child.pid) return;
  if (isWindows()) {
    try {
      const killer = spawn(
        process.env.ComSpec ? "taskkill" : "taskkill.exe",
        ["/PID", String(child.pid), "/T", "/F"],
        { windowsHide: true, stdio: "ignore" }
      );
      killer.on("error", () => undefined);
    } catch {
      // ignora
    }
  } else {
    child.kill("SIGTERM");
    setTimeout(() => {
      if (!child.killed) child.kill("SIGKILL");
    }, 500).unref?.();
  }
  try {
    child.kill();
  } catch {
    // ignora
  }
}

function mapEvidence(events: unknown[]): AgentExecutionEvidence[] {
  const evidence: AgentExecutionEvidence[] = [];
  for (const raw of events) {
    if (!raw || typeof raw !== "object") continue;
    const event = raw as {
      type?: string;
      toolName?: string;
      description?: string;
      ok?: boolean;
    };
    if (typeof event.type === "string" && event.type.startsWith("tool_")) {
      evidence.push({
        type: event.type,
        ...(typeof event.toolName === "string" ? { toolName: event.toolName } : {}),
        ...(typeof event.description === "string"
          ? { description: event.description.slice(0, 500) }
          : {}),
        ...(typeof event.ok === "boolean" ? { ok: event.ok } : {}),
      });
      if (evidence.length >= 50) break;
    }
  }
  return evidence;
}

export class CommandCodeAdapter implements AgentExecutionAdapter {
  readonly name = "command-code";
  private readonly model: string;
  private readonly effort: string;
  private readonly defaultMaxTurns: number;
  private readonly defaultTimeoutMs: number;
  private readonly cwd: string;
  private readonly skipOnboarding: boolean;
  private readonly noAutoUpdate: boolean;
  private readonly cli: ResolvedCli;
  private readonly active = new Map<string, ActiveExecution>();

  constructor(options: CommandCodeAdapterOptions = {}) {
    this.cli = resolveCommandCodeCli(options);
    const model =
      options.model ?? process.env.COMMAND_CODE_MODEL ?? DEFAULT_COMMAND_CODE_MODEL;
    this.model = MODEL_RE.test(model) ? model : DEFAULT_COMMAND_CODE_MODEL;
    const effort = options.effort ?? process.env.COMMAND_CODE_EFFORT ?? "low";
    this.effort = VALID_EFFORTS.has(effort) ? effort : "low";
    this.defaultMaxTurns = options.maxTurns ?? 25;
    this.defaultTimeoutMs = options.timeoutMs ?? 180_000;
    this.cwd = options.cwd ?? process.env.COMMAND_CODE_CWD ?? process.cwd();
    this.skipOnboarding = options.skipOnboarding ?? true;
    this.noAutoUpdate = options.noAutoUpdate ?? true;
  }

  describe() {
    return {
      name: this.name,
      model: this.model,
      available: this.cli.available,
      command: this.cli.display,
      detail: this.cli.detail,
    };
  }

  private buildArgs(request: AgentExecutionRequest): string[] {
    const maxTurns = Math.max(
      1,
      Math.min(100, Math.floor(request.maxTurns ?? this.defaultMaxTurns))
    );
    const args = [...this.cli.baseArgs, "-p"];
    args.push("--output-format", "json");
    args.push("--model", this.model);
    args.push("--max-turns", String(maxTurns));
    args.push("--effort", this.effort);
    if (this.skipOnboarding) args.push("--skip-onboarding");
    if (this.noAutoUpdate) args.push("--no-auto-update");

    const sessionId = request.agent.sessionId;
    if (sessionId && SESSION_RE.test(sessionId)) {
      args.push("--resume", sessionId);
    }
    return args;
  }

  private spawnCli(args: string[]): ChildProcess {
    const env = { ...process.env };
    if (this.cli.useCmdShell && isWindows()) {
      const comspec = process.env.ComSpec ?? "cmd.exe";
      const commandLine = [this.cli.bin, ...args].map(quoteWinArg).join(" ");
      return spawn(comspec, ["/d", "/s", "/c", commandLine], {
        cwd: this.cwd,
        env,
        windowsVerbatimArguments: true,
        windowsHide: true,
        stdio: ["pipe", "pipe", "pipe"],
      });
    }
    return spawn(this.cli.bin, args, {
      cwd: this.cwd,
      env,
      windowsHide: true,
      stdio: ["pipe", "pipe", "pipe"],
    });
  }

  async execute(
    request: AgentExecutionRequest
  ): Promise<Result<AgentExecutionResult, Error>> {
    const startedAt = Date.now();
    const executionId =
      request.executionId ??
      `exec_${randomUUID().replace(/-/g, "").slice(0, 12)}`;

    if (!this.cli.available) {
      return err(
        new Error(
          `Command Code CLI indisponível: ${this.cli.detail ?? "não encontrado"}`
        )
      );
    }

    const args = this.buildArgs(request);
    const prompt = buildStructuredPrompt(request);
    const timeoutMs = request.timeoutMs ?? this.defaultTimeoutMs;

    return new Promise<Result<AgentExecutionResult, Error>>((resolve) => {
      let settled = false;
      let timedOut = false;
      let cancelled = false;
      let timer: NodeJS.Timeout | undefined;
      let stderrTail = "";
      let lineBuffer = "";
      let resultFrame: {
        subtype?: string;
        sessionId?: string;
        stopReason?: string;
        usage?: Record<string, unknown>;
        durationMs?: number;
        finalText?: string;
        error?: { message?: string; type?: string };
      } | null = null;
      const events: unknown[] = [];

      const child = this.spawnCli(args);

      const settle = (outcome: Result<AgentExecutionResult, Error>) => {
        if (settled) return;
        settled = true;
        if (timer) clearTimeout(timer);
        this.active.delete(executionId);
        resolve(outcome);
      };

      const cancel = () => {
        if (settled) return;
        cancelled = true;
        killTree(child);
        settle(err(new Error("Execução cancelada")));
      };

      this.active.set(executionId, { child, cancel });

      const handleLine = (line: string) => {
        const trimmed = line.trim();
        if (!trimmed.startsWith("{")) return;
        try {
          const parsed = JSON.parse(trimmed) as {
            type?: string;
            event?: unknown;
            [key: string]: unknown;
          };
          if (parsed.type === "result") {
            resultFrame = parsed as typeof resultFrame;
          } else if (parsed.type === "event" && parsed.event) {
            events.push(parsed.event);
          }
        } catch {
          // linha não-JSON é ignorada
        }
      };

      child.stdout?.on("data", (chunk: Buffer | string) => {
        lineBuffer += chunk.toString();
        let newline = lineBuffer.indexOf("\n");
        while (newline >= 0) {
          handleLine(lineBuffer.slice(0, newline));
          lineBuffer = lineBuffer.slice(newline + 1);
          newline = lineBuffer.indexOf("\n");
        }
      });

      child.stderr?.on("data", (chunk: Buffer | string) => {
        stderrTail = (stderrTail + chunk.toString()).slice(-2000);
      });

      child.on("error", (error: Error) => {
        settle(
          err(
            new Error(
              `Falha ao iniciar Command Code CLI (${this.cli.display}): ${error.message}`
            )
          )
        );
      });

      child.on("close", (code: number | null) => {
        if (lineBuffer.trim()) handleLine(lineBuffer);
        if (settled) return;

        if (cancelled) {
          settle(err(new Error("Execução cancelada")));
          return;
        }
        if (timedOut) {
          settle(
            err(
              new Error(
                `Timeout de ${timeoutMs}ms na execução do Command Code`
              )
            )
          );
          return;
        }

        const evidence = mapEvidence(events);
        const durationMs = Date.now() - startedAt;

        if (resultFrame) {
          const subtype = resultFrame.subtype ?? "error";
          if (subtype === "success") {
            settle(
              ok({
                executionId,
                ...(resultFrame.sessionId
                  ? { sessionId: resultFrame.sessionId }
                  : {}),
                text: resultFrame.finalText ?? "",
                adapter: this.name,
                ...(resultFrame.usage ? { usage: resultFrame.usage } : {}),
                durationMs: resultFrame.durationMs ?? durationMs,
                ...(resultFrame.stopReason
                  ? { stopReason: resultFrame.stopReason }
                  : {}),
                subtype,
                evidence,
              })
            );
            return;
          }
          if (subtype === "max_turns") {
            const partial = resultFrame.finalText
              ? ` Resposta parcial: ${resultFrame.finalText.slice(0, 500)}`
              : "";
            settle(
              err(
                new Error(
                  `Limite máximo de turnos atingido no Command Code.${partial}`
                )
              )
            );
            return;
          }
          const message =
            resultFrame.error?.message ||
            resultFrame.error?.type ||
            stderrTail.trim() ||
            `Command Code retornou erro (${subtype})`;
          settle(err(new Error(message)));
          return;
        }

        const codeName =
          code !== null ? EXIT_CODES[code] ?? `EXIT_${code}` : "SEM_CÓDIGO";
        const stderr = stderrTail.trim();
        settle(
          err(
            new Error(
              `Command Code CLI terminou sem resultado (código ${code ?? "null"}, ${codeName})${
                stderr ? `: ${stderr}` : ""
              }`
            )
          )
        );
      });

      timer = setTimeout(() => {
        if (settled) return;
        timedOut = true;
        killTree(child);
        settle(
          err(new Error(`Timeout de ${timeoutMs}ms na execução do Command Code`))
        );
      }, timeoutMs);

      try {
        child.stdin?.write(prompt);
        child.stdin?.end();
      } catch (caught) {
        const message = caught instanceof Error ? caught.message : String(caught);
        killTree(child);
        settle(err(new Error(`Falha ao enviar prompt ao Command Code: ${message}`)));
      }
    });
  }

  cancel(executionId: string): boolean {
    const active = this.active.get(executionId);
    if (!active) return false;
    active.cancel();
    return true;
  }

  async close(): Promise<void> {
    for (const [, active] of this.active) {
      active.cancel();
    }
    this.active.clear();
  }
}
