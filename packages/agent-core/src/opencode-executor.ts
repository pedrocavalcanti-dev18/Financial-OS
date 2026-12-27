/**
 * @ai-company-os/agent-core/opencode-executor
 * Adaptador alternativo usando o host embarcado do @opencode/sdk.
 * Mantido para permitir trocar o motor de execução sem alterar o OS.
 */

import { randomUUID } from "node:crypto";
import { ok, err, type Result } from "@ai-company-os/shared";
import type {
  AgentExecutionAdapter,
  AgentExecutionRequest,
  AgentExecutionResult,
} from "./types.js";
import { buildStructuredPrompt } from "./prompt.js";

interface OpenCodeSessionInfo {
  id: string;
}

interface OpenCodeModelInput {
  id: string;
  providerID: string;
  variant?: string;
}

interface OpenCodeSessionsLike {
  create(input: {
    title?: string;
    model?: OpenCodeModelInput | null;
  }): Promise<OpenCodeSessionInfo>;
  prompt(input: { sessionID: string; text: string }): Promise<{ id: string }>;
  switchModel?(input: {
    sessionID: string;
    model: OpenCodeModelInput;
  }): Promise<void>;
}

interface OpenCodeMessageRecord {
  id?: string;
  type?: string;
  outcome?: string;
  content?: unknown;
  error?: { message?: string; type?: string; status?: number };
}

export interface OpenCodeHostLike {
  sessions: OpenCodeSessionsLike;
  message?: {
    list(input: { sessionID: string }): Promise<{
      data?: OpenCodeMessageRecord[];
    }>;
  };
  close(): Promise<void>;
}

export interface OpenCodeExecutorOptions {
  hostFactory?: () => Promise<OpenCodeHostLike>;
  pollIntervalMs?: number;
  timeoutMs?: number;
}

function extractAssistantText(content: unknown): string {
  if (!Array.isArray(content)) return "";
  return content
    .filter(
      (part): part is { type: string; text: string } =>
        !!part &&
        typeof part === "object" &&
        (part as { type?: unknown }).type === "text" &&
        typeof (part as { text?: unknown }).text === "string"
    )
    .map((part) => part.text)
    .join("\n")
    .trim();
}

function toOpenCodeModel(
  request: AgentExecutionRequest
): OpenCodeModelInput | undefined {
  const model = request.agent.model?.model;
  if (!model) return undefined;
  return {
    id: model,
    providerID: request.agent.model.provider || "opencode",
    ...(request.agent.model.effort && request.agent.model.effort !== "off"
      ? { variant: request.agent.model.effort }
      : {}),
  };
}

async function createDefaultHost(): Promise<OpenCodeHostLike> {
  const specifier: string = "@opencode/sdk";
  const mod = (await import(specifier)) as {
    OpenCode?: { create?: () => Promise<OpenCodeHostLike> };
  };
  const factory = mod.OpenCode?.create;
  if (typeof factory !== "function") {
    throw new Error("OpenCode SDK não expõe OpenCode.create()");
  }
  return factory();
}

export class OpenCodeExecutor implements AgentExecutionAdapter {
  readonly name = "opencode";
  private host: OpenCodeHostLike | null = null;
  private hostPromise: Promise<OpenCodeHostLike> | null = null;
  private hostError: Error | null = null;
  private sessionByAgent = new Map<string, string>();
  private cancelled = new Set<string>();
  private readonly hostFactory: () => Promise<OpenCodeHostLike>;
  private readonly pollIntervalMs: number;
  private readonly timeoutMs: number;

  constructor(options: OpenCodeExecutorOptions = {}) {
    this.hostFactory = options.hostFactory ?? createDefaultHost;
    this.pollIntervalMs = options.pollIntervalMs ?? 200;
    this.timeoutMs = options.timeoutMs ?? 120_000;
  }

  describe() {
    return {
      name: this.name,
      model: "opencode-default",
      available: this.host !== null || this.hostError === null,
      detail: this.hostError?.message,
    };
  }

  getStatus(): "idle" | "ready" | "error" {
    if (this.host) return "ready";
    if (this.hostError) return "error";
    return "idle";
  }

  getLastError(): string | null {
    return this.hostError?.message ?? null;
  }

  private async ensureHost(): Promise<OpenCodeHostLike> {
    if (this.host) return this.host;
    if (!this.hostPromise) {
      this.hostError = null;
      this.hostPromise = this.hostFactory()
        .then((host) => {
          this.host = host;
          return host;
        })
        .catch((caught: unknown) => {
          this.hostError =
            caught instanceof Error ? caught : new Error(String(caught));
          this.hostPromise = null;
          throw this.hostError;
        });
    }
    return this.hostPromise;
  }

  private async listMessages(
    host: OpenCodeHostLike,
    sessionID: string
  ): Promise<OpenCodeMessageRecord[]> {
    if (!host.message?.list) return [];
    const response = await host.message.list({ sessionID });
    return Array.isArray(response.data) ? response.data : [];
  }

  private async ensureSession(
    host: OpenCodeHostLike,
    request: AgentExecutionRequest
  ): Promise<string> {
    const agent = request.agent;
    const cached = this.sessionByAgent.get(agent.id) ?? agent.sessionId ?? undefined;
    const model = toOpenCodeModel(request);

    if (cached) {
      this.sessionByAgent.set(agent.id, cached);
      if (model && host.sessions.switchModel) {
        try {
          await host.sessions.switchModel({ sessionID: cached, model });
        } catch {
          // best-effort
        }
      }
      return cached;
    }

    const session = await host.sessions.create({
      title: `${agent.name} (${agent.department})`,
      ...(model ? { model } : {}),
    });
    this.sessionByAgent.set(agent.id, session.id);
    return session.id;
  }

  async execute(
    request: AgentExecutionRequest
  ): Promise<Result<AgentExecutionResult, Error>> {
    const startedAt = Date.now();
    const executionId =
      request.executionId ??
      `exec_${randomUUID().replace(/-/g, "").slice(0, 12)}`;

    let host: OpenCodeHostLike;
    try {
      host = await this.ensureHost();
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : String(caught);
      return err(new Error(`Falha ao iniciar OpenCode SDK: ${message}`));
    }

    const timeoutMs = request.timeoutMs ?? this.timeoutMs;

    try {
      const sessionId = await this.ensureSession(host, request);
      const before = await this.listMessages(host, sessionId).catch(() => []);
      const seenIds = new Set(
        before
          .map((m) => m.id)
          .filter((id): id is string => typeof id === "string")
      );

      const prompt = buildStructuredPrompt(request);
      await host.sessions.prompt({
        sessionID: sessionId,
        text: prompt,
      });

      const deadline = Date.now() + timeoutMs;
      while (Date.now() < deadline) {
        if (this.cancelled.has(executionId)) {
          return err(new Error("Execução cancelada"));
        }
        await new Promise((resolve) => setTimeout(resolve, this.pollIntervalMs));
        const messages = await this.listMessages(host, sessionId).catch(() => []);
        const fresh = messages.filter(
          (m) => typeof m.id === "string" && !seenIds.has(m.id)
        );
        const idle = fresh.find((m) => m.type === "idle");
        if (!idle) continue;

        if (idle.outcome === "failed" || idle.outcome === "interrupted") {
          const reason =
            idle.error?.message ||
            (idle.outcome === "interrupted"
              ? "Execução interrompida"
              : "Execução falhou no provedor");
          const status = idle.error?.status ? ` (HTTP ${idle.error.status})` : "";
          return err(new Error(`${reason}${status}`));
        }

        if (idle.outcome === "succeeded") {
          const text = fresh
            .filter((m) => m.type === "assistant")
            .map((m) => extractAssistantText(m.content))
            .filter(Boolean)
            .join("\n\n")
            .trim();
          return ok({
            executionId,
            sessionId,
            text,
            adapter: this.name,
            durationMs: Date.now() - startedAt,
            stopReason: "end_turn",
            subtype: "success",
            evidence: [],
          });
        }
      }

      return err(
        new Error(
          `Timeout de ${timeoutMs}ms aguardando resposta do OpenCode (sessão ${sessionId})`
        )
      );
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : String(caught);
      return err(new Error(`Erro ao executar no OpenCode: ${message}`));
    } finally {
      this.cancelled.delete(executionId);
    }
  }

  cancel(executionId: string): boolean {
    this.cancelled.add(executionId);
    return true;
  }

  async close(): Promise<void> {
    const host = this.host;
    this.host = null;
    this.hostPromise = null;
    this.hostError = null;
    this.sessionByAgent.clear();
    this.cancelled.clear();
    if (host) {
      await host.close().catch(() => undefined);
    }
  }
}
