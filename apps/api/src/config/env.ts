/**
 * Configuração de ambiente validada com Zod.
 * Carrega o .env da raiz do repositório antes de validar as variáveis.
 * Nunca exiba credenciais reais nos logs.
 */

import dotenv from "dotenv";
import { resolve } from "path";
import { z } from "zod";

dotenv.config({ path: resolve(__dirname, "../../../../.env") });

const BaseEnvSchema = z.object({
  NODE_ENV: z
    .enum(["development", "staging", "production", "test"])
    .default("development"),
  PORT: z.coerce.number().int().positive().default(3333),
  API_URL: z.string().url().default("http://localhost:3333"),
  DASHBOARD_URL: z.string().url().default("http://localhost:3000"),
  DATABASE_URL: z.string().url("DATABASE_URL deve ser uma URL válida"),
  REDIS_URL: z.string().url("REDIS_URL deve ser uma URL válida"),
  JWT_SECRET: z
    .string()
    .min(16, "JWT_SECRET deve ter pelo menos 16 caracteres"),
  JWT_EXPIRES_IN: z.string().min(2).default("7d"),
  PERSISTENCE: z.enum(["memory", "postgres"]).optional(),
  OPENCODE_TIMEOUT_MS: z.coerce.number().int().positive().default(120000),
  // Ordem 003 — motor de execução
  EXECUTION_ADAPTER: z
    .enum(["command-code", "opencode"])
    .default("command-code"),
  COMMAND_CODE_MODEL: z
    .string()
    .default("deepseek/deepseek-v4.1-flash"),
  COMMAND_CODE_EFFORT: z
    .enum(["off", "low", "medium", "high", "max"])
    .default("low"),
  COMMAND_CODE_TIMEOUT_MS: z.coerce.number().int().positive().default(180000),
  COMMAND_CODE_CWD: z.string().optional(),
  ORCHESTRATOR_MAX_CONCURRENT: z.coerce.number().int().min(1).max(8).default(2),
  // Embeddings opcionais (não alteram o modelo principal de execução)
  EMBEDDING_PROVIDER: z
    .enum(["disabled", "openai-compatible"])
    .default("disabled"),
  EMBEDDING_MODEL: z
    .string()
    .trim()
    .min(1)
    .default("text-embedding-3-small"),
  EMBEDDING_BASE_URL: z
    .string()
    .url("EMBEDDING_BASE_URL deve ser uma URL válida")
    .default("https://api.openai.com/v1"),
  EMBEDDING_API_KEY: z.string().trim().min(1).optional(),
  EMBEDDING_TIMEOUT_MS: z.coerce.number().int().positive().default(30000),
}).superRefine((value, ctx) => {
  if (
    value.EMBEDDING_PROVIDER === "openai-compatible" &&
    !value.EMBEDDING_API_KEY
  ) {
    ctx.addIssue({
      code: z.ZodIssueCode.custom,
      path: ["EMBEDDING_API_KEY"],
      message:
        "EMBEDDING_API_KEY é obrigatória quando EMBEDDING_PROVIDER=openai-compatible",
    });
  }
});

const EnvSchema = BaseEnvSchema.transform((value) => ({
  ...value,
  PERSISTENCE:
    value.PERSISTENCE ??
    (value.NODE_ENV === "production" ? ("postgres" as const) : ("memory" as const)),
}));

export type Env = z.infer<typeof EnvSchema>;

let cached: Env | undefined;

export function getEnv(): Env {
  if (!cached) {
    const parsed = EnvSchema.safeParse(process.env);
    if (!parsed.success) {
      const issues = parsed.error.issues
        .map((issue) => `${issue.path.join(".")}: ${issue.message}`)
        .join("; ");
      throw new Error(`Configuração de ambiente inválida: ${issues}`);
    }
    cached = parsed.data;
  }
  return cached;
}

export const env: Env = getEnv();
