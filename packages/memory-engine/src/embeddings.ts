/**
 * Provedor de embeddings opcional (compatível com API OpenAI /embeddings).
 * Desativado por padrão; não altera o modelo principal de execução dos agentes.
 * A dimensão padrão (1536) corresponde à coluna agent_memories.embedding.
 */

export interface EmbeddingProvider {
  readonly name: string;
  readonly model: string;
  readonly dimensions: number;
  embed(text: string): Promise<number[]>;
}

export interface OpenAICompatibleEmbeddingOptions {
  apiKey: string;
  model?: string;
  baseUrl?: string;
  dimensions?: number;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
}

interface EmbeddingApiResponse {
  data?: Array<{ embedding?: unknown }>;
  error?: { message?: unknown };
}

function extractErrorMessage(payload: unknown): string {
  if (!payload || typeof payload !== "object") return "";
  const error = (payload as EmbeddingApiResponse).error;
  if (!error || typeof error.message !== "string") return "";
  return error.message.slice(0, 300);
}

export class OpenAICompatibleEmbeddingProvider implements EmbeddingProvider {
  readonly name = "openai-compatible";
  readonly model: string;
  readonly dimensions: number;
  private readonly apiKey: string;
  private readonly baseUrl: string;
  private readonly timeoutMs: number;
  private readonly fetchImpl: typeof fetch;

  constructor(options: OpenAICompatibleEmbeddingOptions) {
    if (!options.apiKey || !options.apiKey.trim()) {
      throw new Error(
        "EMBEDDING_API_KEY é obrigatória para o provedor openai-compatible"
      );
    }
    this.apiKey = options.apiKey.trim();
    this.model = (options.model ?? "text-embedding-3-small").trim();
    if (!this.model) throw new Error("EMBEDDING_MODEL não pode ser vazio");
    this.dimensions = options.dimensions ?? 1536;
    if (!Number.isInteger(this.dimensions) || this.dimensions <= 0) {
      throw new Error("Dimensão de embedding inválida");
    }
    this.baseUrl = (options.baseUrl ?? "https://api.openai.com/v1").replace(
      /\/+$/,
      ""
    );
    try {
      new URL(this.baseUrl);
    } catch {
      throw new Error("EMBEDDING_BASE_URL inválida");
    }
    this.timeoutMs = options.timeoutMs ?? 30_000;
    if (!Number.isFinite(this.timeoutMs) || this.timeoutMs <= 0) {
      throw new Error("EMBEDDING_TIMEOUT_MS inválido");
    }
    this.fetchImpl = options.fetchImpl ?? fetch;
  }

  async embed(text: string): Promise<number[]> {
    const input = text.trim();
    if (!input) throw new Error("Texto para embedding não pode ser vazio");

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    try {
      let response: Response;
      try {
        response = await this.fetchImpl(`${this.baseUrl}/embeddings`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${this.apiKey}`,
          },
          body: JSON.stringify({
            model: this.model,
            input,
            dimensions: this.dimensions,
          }),
          signal: controller.signal,
        });
      } catch (error) {
        if (
          error instanceof Error &&
          (error.name === "AbortError" ||
            error.name === "TimeoutError")
        ) {
          throw new Error(
            `Timeout de ${this.timeoutMs}ms ao gerar embedding`
          );
        }
        throw new Error(
          `Falha de rede ao gerar embedding: ${
            error instanceof Error ? error.message : String(error)
          }`
        );
      }

      const raw = await response.text();
      let payload: unknown = null;
      try {
        payload = raw ? JSON.parse(raw) : null;
      } catch {
        payload = null;
      }

      if (!response.ok) {
        const detail = extractErrorMessage(payload);
        throw new Error(
          `Falha ao gerar embedding (HTTP ${response.status})${
            detail ? `: ${detail}` : ""
          }`
        );
      }

      const embedding = (payload as EmbeddingApiResponse | null)?.data?.[0]
        ?.embedding;
      if (
        !Array.isArray(embedding) ||
        embedding.length !== this.dimensions ||
        !embedding.every(
          (value) =>
            typeof value === "number" && Number.isFinite(value)
        )
      ) {
        throw new Error(
          `Resposta de embedding inválida: esperado array de ${this.dimensions} números finitos`
        );
      }
      return embedding as number[];
    } finally {
      clearTimeout(timer);
    }
  }
}
