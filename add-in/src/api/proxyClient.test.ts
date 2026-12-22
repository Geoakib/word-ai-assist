import { afterEach, describe, expect, it, vi } from "vitest";

import { listProviderModels, PROXY_URL, ProxyRequestError, saveProviderConfig } from "./proxyClient";
import type { ProviderConfigInput } from "../types";

const SAMPLE_CONFIG: ProviderConfigInput = {
  provider: "Example AI",
  base_url: "https://api.example.test/v1",
  model: "example-model",
  protocol: "chat",
  api_key: "provider-ui-key-12345678",
};

interface CapturedRequest {
  url: string;
  headers: Record<string, string>;
  method: string;
  body: string;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubFetch(response: Response, captured?: CapturedRequest): void {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      if (captured) {
        captured.url = String(input);
        captured.method = init?.method ?? "GET";
        captured.headers = { ...(init?.headers as Record<string, string>) };
        captured.body = String(init?.body ?? "");
      }
      return response;
    }),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("saveProviderConfig client", () => {
  it("posts the full provider config to the local endpoint with the custom header", async () => {
    const captured: CapturedRequest = { url: "", headers: {}, method: "", body: "" };
    stubFetch(jsonResponse({ provider_configured: true, api_key_configured: true, warning: null }), captured);

    const result = await saveProviderConfig(SAMPLE_CONFIG);

    expect(result).toEqual({ warning: null, keyStorage: undefined });
    expect(captured.url).toBe(`${PROXY_URL}/v1/config/provider`);
    expect(captured.method).toBe("POST");
    expect(captured.headers["Content-Type"]).toBe("application/json");
    expect(captured.headers.Accept).toBe("application/json");
    expect(captured.headers["X-Word-AI-Assist"]).toBe("1");
    expect(JSON.parse(captured.body)).toEqual(SAMPLE_CONFIG);
  });

  it("posts a keyless local provider config", async () => {
    const captured: CapturedRequest = { url: "", headers: {}, method: "", body: "" };
    stubFetch(jsonResponse({ provider_configured: true, api_key_configured: false, warning: null }), captured);
    const localConfig: ProviderConfigInput = {
      provider: "Ollama (local)",
      base_url: "http://localhost:11434/v1",
      model: "llama3.2",
      protocol: "chat",
      api_key: "",
    };

    await expect(saveProviderConfig(localConfig)).resolves.toEqual({ warning: null, keyStorage: undefined });
    expect(JSON.parse(captured.body)).toEqual(localConfig);
  });

  it("returns a server warning when an OS environment override is present", async () => {
    stubFetch(jsonResponse({ provider_configured: true, warning: "Settings take precedence after restart." }));

    await expect(saveProviderConfig(SAMPLE_CONFIG)).resolves.toEqual({
      warning: "Settings take precedence after restart.",
      keyStorage: undefined,
    });
  });

  it("surfaces the key storage mode returned by the proxy", async () => {
    stubFetch(
      jsonResponse({
        provider_configured: true,
        key_storage: "env",
        warning: "The API key was written to plaintext proxy/.env.",
      }),
    );

    await expect(saveProviderConfig(SAMPLE_CONFIG)).resolves.toEqual({
      warning: "The API key was written to plaintext proxy/.env.",
      keyStorage: "env",
    });
  });

  it("surfaces a structured provider-save failure from the proxy", async () => {
    stubFetch(
      jsonResponse(
        {
          detail: {
            code: "invalid_provider_config",
            message: "Remote API base URLs must use https://.",
          },
        },
        422,
      ),
    );

    const failure = await saveProviderConfig(SAMPLE_CONFIG).catch((error: unknown) => error);

    expect(failure).toBeInstanceOf(ProxyRequestError);
    expect(failure).toMatchObject({
      name: "ProxyRequestError",
      code: "invalid_provider_config",
      status: 422,
      message: "Remote API base URLs must use https://.",
    });
  });

  it("reports an unreachable proxy as a typed error", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );

    await expect(saveProviderConfig(SAMPLE_CONFIG)).rejects.toMatchObject({
      name: "ProxyRequestError",
      code: "proxy_unreachable",
      message: expect.stringContaining("Start Word AI Assist.cmd"),
    });
  });

  it("rejects an unexpected non-confirming response", async () => {
    stubFetch(jsonResponse({ provider_configured: false }));

    await expect(saveProviderConfig(SAMPLE_CONFIG)).rejects.toMatchObject({
      name: "ProxyRequestError",
      code: "invalid_provider_response",
    });
  });

  it("lists provider models through the local config/models endpoint", async () => {
    const captured: CapturedRequest = { url: "", headers: {}, method: "", body: "" };
    stubFetch(jsonResponse({ ok: true, models: ["model-a", "model-b", 4], count: 2 }), captured);

    const result = await listProviderModels({
      base_url: "https://api.example.test/v1",
      protocol: "chat",
      api_key: "candidate-key-123456",
      keep_existing_key: true,
    });

    expect(captured.url).toBe(`${PROXY_URL}/v1/config/models`);
    expect(captured.method).toBe("POST");
    expect(captured.headers["X-Word-AI-Assist"]).toBe("1");
    expect(JSON.parse(captured.body)).toMatchObject({
      base_url: "https://api.example.test/v1",
      protocol: "chat",
      api_key: "candidate-key-123456",
      keep_existing_key: true,
    });
    expect(result).toMatchObject({ ok: true, models: ["model-a", "model-b"], count: 2 });
  });
});
