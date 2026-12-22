import { describe, expect, it } from "vitest";

import {
  DEFAULT_PROVIDER_PRESET,
  PROVIDER_PRESETS,
  getProviderPreset,
  inferProviderPresetId,
  isLocalBaseUrl,
} from "./providers";

describe("provider presets", () => {
  it("exposes stable ids and supported protocols for every preset", () => {
    expect(PROVIDER_PRESETS.length).toBeGreaterThanOrEqual(8);
    expect(new Set(PROVIDER_PRESETS.map((preset) => preset.id)).size).toBe(PROVIDER_PRESETS.length);
    for (const preset of PROVIDER_PRESETS) {
      expect(["chat", "messages"]).toContain(preset.protocol);
      expect(preset.label.length).toBeGreaterThan(2);
      expect(preset.description.length).toBeGreaterThan(5);
    }
  });

  it("defaults to an OpenAI-compatible remote preset and includes local and Anthropic options", () => {
    expect(DEFAULT_PROVIDER_PRESET.id).toBe("openai");
    expect(DEFAULT_PROVIDER_PRESET.protocol).toBe("chat");
    expect(DEFAULT_PROVIDER_PRESET.baseUrl.startsWith("https://")).toBe(true);
    expect(getProviderPreset("anthropic").protocol).toBe("messages");
    expect(getProviderPreset("ollama").baseUrl).toBe("http://localhost:11434/v1");
    expect(getProviderPreset("lmstudio").baseUrl).toBe("http://localhost:1234/v1");
  });

  it("falls back to the default preset for unknown ids", () => {
    expect(getProviderPreset("does-not-exist")).toBe(DEFAULT_PROVIDER_PRESET);
  });
});

describe("provider preset inference", () => {
  it("matches presets by normalized base URL regardless of trailing slash", () => {
    expect(inferProviderPresetId("https://api.openai.com/v1/", "chat")).toBe("openai");
    expect(inferProviderPresetId("https://api.anthropic.com/v1", "messages")).toBe("anthropic");
    expect(inferProviderPresetId("http://localhost:11434/v1/", "chat")).toBe("ollama");
  });

  it("strips a full endpoint suffix before matching", () => {
    expect(inferProviderPresetId("https://api.openai.com/v1/chat/completions", "chat")).toBe("openai");
    expect(inferProviderPresetId("https://api.anthropic.com/v1/messages", "messages")).toBe("anthropic");
  });

  it("uses the matching custom preset for unknown endpoints", () => {
    expect(inferProviderPresetId("https://llm.internal.example/v1", "chat")).toBe("custom-chat");
    expect(inferProviderPresetId("https://llm.internal.example/v1", "messages")).toBe("custom-messages");
    expect(inferProviderPresetId("", "messages")).toBe("custom-messages");
    expect(inferProviderPresetId("", "chat")).toBe("custom-chat");
  });
});

describe("local base URL detection", () => {
  it("detects localhost, subdomains, 127.0.0.1, and ::1", () => {
    expect(isLocalBaseUrl("http://localhost:11434/v1")).toBe(true);
    expect(isLocalBaseUrl("https://api.localhost/v1")).toBe(true);
    expect(isLocalBaseUrl("http://127.0.0.1:1234/v1")).toBe(true);
    expect(isLocalBaseUrl("http://[::1]:8080/v1")).toBe(true);
  });

  it("rejects remote and malformed URLs", () => {
    expect(isLocalBaseUrl("https://api.openai.com/v1")).toBe(false);
    expect(isLocalBaseUrl("https://localhost.example.com/v1")).toBe(false);
    expect(isLocalBaseUrl("not a url")).toBe(false);
    expect(isLocalBaseUrl("")).toBe(false);
  });
});
