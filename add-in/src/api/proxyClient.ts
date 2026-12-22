import type {
  AssistantStreamEvent,
  ChatTurn,
  ContextPayload,
  HealthResponse,
  ProviderConfigInput,
  ProviderModelsInput,
  ProviderModelsResult,
  ProviderTestResult,
  RequestKind,
} from "../types";
import { createSSEParser } from "./sse";

export const DEFAULT_PROXY_URL = "https://localhost:8787";

export const PROXY_URL = (import.meta.env.VITE_PROXY_URL?.trim() || DEFAULT_PROXY_URL).replace(/\/+$/, "");

export class ProxyRequestError extends Error {
  readonly code: string;
  readonly status?: number;
  readonly retryable: boolean;

  constructor(message: string, options: { code?: string; status?: number; retryable?: boolean } = {}) {
    super(message);
    this.name = "ProxyRequestError";
    this.code = options.code ?? "proxy_error";
    this.status = options.status;
    this.retryable = Boolean(options.retryable);
  }
}

export interface StreamAssistantArgs {
  kind: RequestKind;
  sessionId: string;
  messages: ChatTurn[];
  context: ContextPayload;
  quickAction?: string | null;
  signal: AbortSignal;
  onEvent: (event: AssistantStreamEvent) => void;
}

const KNOWN_EVENTS = new Set([
  "meta",
  "delta",
  "status",
  "proposal",
  "warning",
  "done",
  "error",
]);

function parseEvent(event: string, raw: string): AssistantStreamEvent | null {
  if (!KNOWN_EVENTS.has(event)) {
    return null;
  }
  let payload: unknown;
  try {
    payload = JSON.parse(raw);
  } catch {
    throw new ProxyRequestError("The local proxy sent a malformed stream event.", {
      code: "invalid_proxy_event",
    });
  }
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new ProxyRequestError("The local proxy sent an unexpected stream event.", {
      code: "invalid_proxy_event",
    });
  }
  return { ...(payload as Record<string, unknown>), type: event } as AssistantStreamEvent;
}

async function toRequestError(response: Response): Promise<ProxyRequestError> {
  let message = `The local proxy returned HTTP ${response.status}.`;
  let code = `http_${response.status}`;
  let retryable = response.status >= 500;

  try {
    const data: unknown = await response.json();
    if (data && typeof data === "object" && "detail" in data) {
      const detail = (data as { detail: unknown }).detail;
      if (typeof detail === "string") {
        message = detail;
      } else if (Array.isArray(detail)) {
        const first = detail[0] as { msg?: unknown; loc?: unknown } | undefined;
        const location = Array.isArray(first?.loc) ? ` (${first.loc.join(".")})` : "";
        message =
          typeof first?.msg === "string"
            ? `Request validation failed: ${first.msg}${location}`
            : "Request validation failed.";
        code = "validation_error";
        retryable = false;
      } else if (detail && typeof detail === "object") {
        const record = detail as { message?: unknown; code?: unknown; retryable?: unknown };
        if (typeof record.message === "string") {
          message = record.message;
        }
        if (typeof record.code === "string") {
          code = record.code;
        }
        if (typeof record.retryable === "boolean") {
          retryable = record.retryable;
        }
      }
    } else if (data && typeof data === "object" && "error" in data) {
      const error = (data as { error: { message?: unknown } }).error;
      if (typeof error?.message === "string") {
        message = error.message;
      }
    }
  } catch {
    // Keep the status-based message when the body is not JSON.
  }

  if (response.status === 503 && code === "not_configured") {
    retryable = false;
  }
  return new ProxyRequestError(message, { code, status: response.status, retryable });
}

export async function getHealth(timeoutMs = 5_000): Promise<HealthResponse> {
  const controller = new AbortController();
  const timer = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(`${PROXY_URL}/health`, {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: controller.signal,
      });
    } catch (error) {
      if (controller.signal.aborted) {
        throw new ProxyRequestError("The local proxy did not respond in time. Is it running?", {
          code: "proxy_timeout",
        });
      }
      throw new ProxyRequestError(
        `Could not reach the local proxy at ${PROXY_URL}. Start the add-in with Start Word AI Assist.cmd (or run .\\start-word.ps1 from the repository root), then click Retry.`,
        { code: "proxy_unreachable" },
      );
    }
    if (!response.ok) {
      throw await toRequestError(response);
    }
    const data = (await response.json()) as Partial<HealthResponse>;
    if (typeof data.status !== "string" || typeof data.api_key_configured !== "boolean") {
      throw new ProxyRequestError("The local proxy returned an unexpected health response.", {
        code: "invalid_health_response",
      });
    }
    return data as HealthResponse;
  } finally {
    globalThis.clearTimeout(timer);
  }
}

export interface SaveProviderResult {
  warning: string | null;
  keyStorage?: "keyring" | "env" | "none";
}

export async function saveProviderConfig(
  config: ProviderConfigInput,
  timeoutMs = 10_000,
): Promise<SaveProviderResult> {
  const controller = new AbortController();
  const timer = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(`${PROXY_URL}/v1/config/provider`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          "X-Word-AI-Assist": "1",
        },
        cache: "no-store",
        signal: controller.signal,
        body: JSON.stringify(config),
      });
    } catch (error) {
      if (controller.signal.aborted) {
        throw new ProxyRequestError("The local proxy did not respond while saving provider settings. Try again.", {
          code: "proxy_timeout",
        });
      }
      throw new ProxyRequestError(
        `Could not reach the local proxy at ${PROXY_URL}. Start the add-in with Start Word AI Assist.cmd (or run .\\start-word.ps1 from the repository root), then try again.`,
        { code: "proxy_unreachable" },
      );
    }
    if (!response.ok) {
      throw await toRequestError(response);
    }

    let data: unknown;
    try {
      data = await response.json();
    } catch {
      throw new ProxyRequestError("The local proxy returned an unexpected provider-save response.", {
        code: "invalid_provider_response",
      });
    }
    const record = data as { provider_configured?: unknown; warning?: unknown; key_storage?: unknown } | null;
    if (!record || record.provider_configured !== true) {
      throw new ProxyRequestError("The local proxy did not confirm that the API provider was saved.", {
        code: "invalid_provider_response",
      });
    }
    const keyStorage =
      record.key_storage === "keyring" || record.key_storage === "env" || record.key_storage === "none"
        ? record.key_storage
        : undefined;
    return {
      warning: typeof record.warning === "string" && record.warning.trim() ? record.warning.trim() : null,
      keyStorage,
    };
  } finally {
    globalThis.clearTimeout(timer);
  }
}

export async function listProviderModels(
  config: ProviderModelsInput,
  timeoutMs = 20_000,
): Promise<ProviderModelsResult> {
  const controller = new AbortController();
  const timer = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(`${PROXY_URL}/v1/config/models`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
          "X-Word-AI-Assist": "1",
        },
        cache: "no-store",
        signal: controller.signal,
        body: JSON.stringify(config),
      });
    } catch (error) {
      if (controller.signal.aborted) {
        throw new ProxyRequestError("Model lookup did not finish in time. Enter the Model ID manually or try again.", {
          code: "provider_models_timeout",
        });
      }
      throw new ProxyRequestError(
        `Could not reach the local proxy at ${PROXY_URL} while loading models. Start the local services with Start Word AI Assist.cmd (or run .\\start-word.ps1 from the repository root), then try again.`,
        { code: "proxy_unreachable" },
      );
    }
    if (!response.ok) {
      throw await toRequestError(response);
    }
    let data: unknown;
    try {
      data = await response.json();
    } catch {
      throw new ProxyRequestError("The local proxy returned an unexpected model-list response.", {
        code: "invalid_provider_models_response",
      });
    }
    const record = data as Partial<ProviderModelsResult> | null;
    if (!record || typeof record.ok !== "boolean") {
      throw new ProxyRequestError("The local proxy returned an unexpected model-list response.", {
        code: "invalid_provider_models_response",
      });
    }
    const models = Array.isArray(record.models)
      ? record.models.filter((model): model is string => typeof model === "string" && model.trim().length > 0)
      : [];
    return {
      ok: record.ok,
      models,
      provider: typeof record.provider === "string" ? record.provider : undefined,
      protocol: typeof record.protocol === "string" ? record.protocol : undefined,
      base_url: typeof record.base_url === "string" ? record.base_url : undefined,
      count: typeof record.count === "number" ? record.count : models.length,
      code: typeof record.code === "string" ? record.code : undefined,
      message: typeof record.message === "string" ? record.message : undefined,
      retryable: typeof record.retryable === "boolean" ? record.retryable : undefined,
      upstream_status: typeof record.upstream_status === "number" ? record.upstream_status : undefined,
    };
  } finally {
    globalThis.clearTimeout(timer);
  }
}

export async function testProviderConnection(timeoutMs = 20_000): Promise<ProviderTestResult> {
  const controller = new AbortController();
  const timer = globalThis.setTimeout(() => controller.abort(), timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(`${PROXY_URL}/v1/config/test`, {
        method: "POST",
        headers: { Accept: "application/json", "X-Word-AI-Assist": "1" },
        cache: "no-store",
        signal: controller.signal,
      });
    } catch (error) {
      if (controller.signal.aborted) {
        throw new ProxyRequestError("The provider connection test did not finish in time. Try again.", {
          code: "provider_test_timeout",
        });
      }
      throw new ProxyRequestError(
        `Could not reach the local proxy at ${PROXY_URL} while testing the provider. Start the local services with Start Word AI Assist.cmd (or run .\\start-word.ps1 from the repository root), then test again.`,
        { code: "proxy_unreachable" },
      );
    }
    if (!response.ok) {
      throw await toRequestError(response);
    }
    let data: unknown;
    try {
      data = await response.json();
    } catch {
      throw new ProxyRequestError("The local proxy returned an unexpected connection-test response.", {
        code: "invalid_provider_test_response",
      });
    }
    const record = data as Partial<ProviderTestResult> | null;
    if (!record || typeof record.ok !== "boolean" || typeof record.message !== "string") {
      throw new ProxyRequestError("The local proxy returned an unexpected connection-test response.", {
        code: "invalid_provider_test_response",
      });
    }
    return {
      ok: record.ok,
      provider: typeof record.provider === "string" ? record.provider : "",
      model: typeof record.model === "string" ? record.model : "",
      message: record.message,
      code: record.code,
      retryable: record.retryable,
      upstream_status: record.upstream_status,
      latency_ms: record.latency_ms,
    };
  } finally {
    globalThis.clearTimeout(timer);
  }
}

export async function streamAssistant(args: StreamAssistantArgs): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${PROXY_URL}/v1/${args.kind}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      cache: "no-store",
      signal: args.signal,
      body: JSON.stringify({
        session_id: args.sessionId,
        messages: args.messages,
        context: args.context,
        quick_action: args.quickAction ?? null,
      }),
    });
  } catch (error) {
    if (args.signal.aborted) {
      throw error;
    }
    throw new ProxyRequestError(
        `Could not reach the local proxy at ${PROXY_URL}. Start Word AI Assist with Start Word AI Assist.cmd (or run .\\start-word.ps1 from the repository root), then click Retry.`,
      { code: "proxy_unreachable" },
    );
  }

  if (!response.ok) {
    throw await toRequestError(response);
  }
  if (!response.body) {
    throw new ProxyRequestError("The local proxy returned an empty response stream.", {
      code: "empty_stream",
    });
  }

  const parser = createSSEParser((eventName, raw) => {
    const event = parseEvent(eventName, raw);
    if (event) {
      args.onEvent(event);
    }
  });

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      if (value) {
        parser.push(decoder.decode(value, { stream: true }));
      }
    }
    parser.push(decoder.decode());
    parser.flush();
  } finally {
    reader.releaseLock();
  }
}
