import type { ProviderProtocol } from "../types";

export interface ProviderPreset {
  id: string;
  label: string;
  protocol: ProviderProtocol;
  baseUrl: string;
  defaultModel: string;
  description: string;
}

export const PROVIDER_PRESETS: ProviderPreset[] = [
  {
    id: "openai",
    label: "OpenAI",
    protocol: "chat",
    baseUrl: "https://api.openai.com/v1",
    defaultModel: "gpt-4.1-mini",
    description: "OpenAI Chat Completions API",
  },
  {
    id: "anthropic",
    label: "Anthropic",
    protocol: "messages",
    baseUrl: "https://api.anthropic.com/v1",
    defaultModel: "claude-sonnet-4-6",
    description: "Anthropic Messages API",
  },
  {
    id: "openrouter",
    label: "OpenRouter",
    protocol: "chat",
    baseUrl: "https://openrouter.ai/api/v1",
    defaultModel: "openai/gpt-4.1-mini",
    description: "OpenAI-compatible Chat Completions",
  },
  {
    id: "groq",
    label: "Groq",
    protocol: "chat",
    baseUrl: "https://api.groq.com/openai/v1",
    defaultModel: "llama-3.3-70b-versatile",
    description: "OpenAI-compatible Chat Completions",
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    protocol: "chat",
    baseUrl: "https://api.deepseek.com/v1",
    defaultModel: "deepseek-chat",
    description: "OpenAI-compatible Chat Completions",
  },
  {
    id: "ollama",
    label: "Ollama (local)",
    protocol: "chat",
    baseUrl: "http://localhost:11434/v1",
    defaultModel: "llama3.2",
    description: "Local Ollama server; API key optional",
  },
  {
    id: "lmstudio",
    label: "LM Studio (local)",
    protocol: "chat",
    baseUrl: "http://localhost:1234/v1",
    defaultModel: "",
    description: "Local LM Studio server; API key optional",
  },
  {
    id: "custom-chat",
    label: "Custom (OpenAI-compatible)",
    protocol: "chat",
    baseUrl: "",
    defaultModel: "",
    description: "Any OpenAI-compatible /chat/completions endpoint",
  },
  {
    id: "custom-messages",
    label: "Custom (Anthropic-compatible)",
    protocol: "messages",
    baseUrl: "",
    defaultModel: "",
    description: "Any Anthropic-compatible /messages endpoint",
  },
];

export const DEFAULT_PROVIDER_PRESET = PROVIDER_PRESETS[0] as ProviderPreset;

export function getProviderPreset(id: string): ProviderPreset {
  return PROVIDER_PRESETS.find((preset) => preset.id === id) ?? DEFAULT_PROVIDER_PRESET;
}

function normalizeUrlForCompare(url: string): string {
  return url
    .trim()
    .replace(/\/+$/, "")
    .replace(/\/(chat\/completions|messages)$/i, "")
    .replace(/\/+$/, "")
    .toLowerCase();
}

export function inferProviderPresetId(baseUrl: string, protocol: ProviderProtocol): string {
  const normalized = normalizeUrlForCompare(baseUrl);
  if (normalized) {
    const matched = PROVIDER_PRESETS.find(
      (preset) => preset.baseUrl && normalizeUrlForCompare(preset.baseUrl) === normalized,
    );
    if (matched) {
      return matched.id;
    }
  }
  return protocol === "messages" ? "custom-messages" : "custom-chat";
}

export function isLocalBaseUrl(baseUrl: string): boolean {
  try {
    const parsed = new URL(baseUrl.trim());
    const host = parsed.hostname.toLowerCase().replace(/^\[|\]$/g, "");
    return host === "localhost" || host.endsWith(".localhost") || host === "127.0.0.1" || host === "::1";
  } catch {
    return false;
  }
}
