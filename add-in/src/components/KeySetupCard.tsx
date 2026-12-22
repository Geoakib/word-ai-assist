import { Eye, EyeOff, KeyRound } from "lucide-react";
import { useId, useMemo, useRef, useState, type FormEvent } from "react";

import type { SaveProviderResult } from "../api/proxyClient";
import {
  DEFAULT_PROVIDER_PRESET,
  PROVIDER_PRESETS,
  getProviderPreset,
  inferProviderPresetId,
  isLocalBaseUrl,
} from "../lib/providers";
import { errorMessage } from "../office/text";
import type {
  ProviderConfigInput,
  ProviderModelsInput,
  ProviderModelsResult,
  ProviderProtocol,
} from "../types";

export interface ProviderInitialConfig {
  provider: string;
  base_url: string;
  model: string;
  protocol: ProviderProtocol;
  has_saved_key?: boolean;
}

export interface KeySetupCardProps {
  initialConfig?: ProviderInitialConfig;
  variant?: "setup" | "settings";
  onSave: (config: ProviderConfigInput) => Promise<SaveProviderResult>;
  onCancel?: () => void;
  onTestConnection?: () => void;
  testingConnection?: boolean;
  connectionTestResult?: { ok: boolean; message: string } | null;
  onLoadModels?: (config: ProviderModelsInput) => Promise<ProviderModelsResult>;
}

function comparableBaseUrl(url: string): string {
  return url
    .trim()
    .replace(/\/+$/, "")
    .replace(/\/(chat\/completions|messages)$/i, "")
    .replace(/\/+$/, "")
    .toLowerCase();
}

function initialPresetId(initialConfig: ProviderInitialConfig | undefined): string {
  if (!initialConfig || (!initialConfig.base_url.trim() && !initialConfig.model.trim())) {
    return DEFAULT_PROVIDER_PRESET.id;
  }
  const protocol: ProviderProtocol = initialConfig.protocol === "messages" ? "messages" : "chat";
  if (initialConfig.base_url.trim()) {
    return inferProviderPresetId(initialConfig.base_url, protocol);
  }
  return protocol === "messages" ? "custom-messages" : "custom-chat";
}

export function KeySetupCard({
  initialConfig,
  variant = "setup",
  onSave,
  onCancel,
  onTestConnection,
  testingConnection = false,
  connectionTestResult = null,
  onLoadModels,
}: KeySetupCardProps) {
  const isSettings = variant === "settings";
  const startingPresetId = useMemo(() => initialPresetId(initialConfig), [initialConfig]);
  const startingPreset = getProviderPreset(startingPresetId);
  const hasSavedTarget = Boolean(initialConfig?.base_url.trim() || initialConfig?.model.trim());

  const [presetId, setPresetId] = useState(startingPresetId);
  const [baseUrl, setBaseUrl] = useState(hasSavedTarget ? (initialConfig?.base_url ?? "") : startingPreset.baseUrl);
  const [model, setModel] = useState(hasSavedTarget ? (initialConfig?.model ?? "") : startingPreset.defaultModel);
  const [protocol, setProtocol] = useState<ProviderProtocol>(
    hasSavedTarget && initialConfig ? initialConfig.protocol : startingPreset.protocol,
  );
  const [apiKey, setApiKey] = useState("");
  const [visible, setVisible] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loadingModels, setLoadingModels] = useState(false);
  const [modelOptions, setModelOptions] = useState<string[]>([]);
  const [modelsMessage, setModelsMessage] = useState<string | null>(null);
  const [modelsError, setModelsError] = useState<string | null>(null);
  const fieldId = useId();
  const keyInputRef = useRef<HTMLInputElement>(null);
  const preset = getProviderPreset(presetId);
  const keyOptional = isLocalBaseUrl(baseUrl.trim() || preset.baseUrl);
  const sameSavedBaseAndProtocol = Boolean(
    initialConfig?.has_saved_key &&
      initialConfig.base_url.trim() &&
      baseUrl.trim() &&
      comparableBaseUrl(baseUrl) === comparableBaseUrl(initialConfig.base_url) &&
      protocol === initialConfig.protocol,
  );
  const canSave = Boolean(
    baseUrl.trim() && model.trim() && (keyOptional || sameSavedBaseAndProtocol || apiKey.trim().length > 0),
  );
  const canLoadModels = Boolean(
    onLoadModels && baseUrl.trim() && (keyOptional || sameSavedBaseAndProtocol || apiKey.trim().length > 0),
  );

  function clearModelDiscovery(): void {
    setModelOptions([]);
    setModelsMessage(null);
    setModelsError(null);
  }

  async function handleLoadModels(): Promise<void> {
    if (!onLoadModels || loadingModels || saving) {
      return;
    }
    const trimmedBase = baseUrl.trim();
    const rawKey = apiKey.trim();
    setModelsError(null);
    setModelsMessage(null);
    if (!trimmedBase) {
      setModelsError("Enter the API base URL first.");
      return;
    }
    if (!keyOptional && !sameSavedBaseAndProtocol && !rawKey) {
      setModelsError("Enter the API key first, or choose a local provider.");
      return;
    }
    if (rawKey && (rawKey.length < 8 || /\s/.test(rawKey))) {
      setModelsError("The API key must be at least 8 characters with no spaces.");
      return;
    }
    setLoadingModels(true);
    try {
      const result = await onLoadModels({
        base_url: trimmedBase,
        protocol,
        api_key: rawKey,
        keep_existing_key: Boolean(!rawKey && sameSavedBaseAndProtocol),
      });
      if (!result.ok) {
        setModelOptions([]);
        setModelsError(result.message ?? "The provider did not return a model list. Enter the Model ID manually.");
        return;
      }
      setModelOptions(result.models);
      if (result.models.length === 0) {
        setModelsMessage("The provider returned no models. Enter the Model ID manually.");
        return;
      }
      const current = model.trim();
      if (!result.models.includes(current)) {
        const first = result.models[0] ?? "";
        if (first) {
          setModel(first);
          setModelsMessage(
            `Loaded ${result.models.length} models from the provider. Selected "${first}"; choose another below or edit the Model ID.`,
          );
        }
      } else {
        setModelsMessage(`Loaded ${result.models.length} models from the provider.`);
      }
      if (error) {
        setError(null);
      }
    } catch (loadError) {
      setModelOptions([]);
      setModelsError(errorMessage(loadError));
    } finally {
      setLoadingModels(false);
    }
  }

  function handlePresetChange(nextId: string): void {
    if (saving) {
      return;
    }
    const next = getProviderPreset(nextId);
    setPresetId(next.id);
    setProtocol(next.protocol);
    setBaseUrl(next.baseUrl);
    setModel(next.defaultModel);
    // Keep any API key the user already typed; switching presets should not erase it.
    clearModelDiscovery();
    setError(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (saving) {
      return;
    }

    const rawKey = apiKey.trim();
    const trimmedBase = baseUrl.trim();
    const trimmedModel = model.trim();

    if (!/^https?:\/\//i.test(trimmedBase)) {
      setError("Enter an API base URL starting with https:// (or http://localhost for a local server).");
      return;
    }
    if (/^http:\/\//i.test(trimmedBase) && !isLocalBaseUrl(trimmedBase)) {
      setError("Remote providers must use https://. Plain http:// is allowed only for localhost, 127.0.0.1, or ::1.");
      return;
    }
    if (!trimmedModel) {
      setError("Enter the model ID you want this provider to use.");
      return;
    }
    if (rawKey && (rawKey.length < 8 || /\s/.test(rawKey))) {
      setError("The API key must be at least 8 characters with no spaces.");
      keyInputRef.current?.focus();
      return;
    }
    if (!rawKey && !keyOptional && !sameSavedBaseAndProtocol) {
      setError("Enter the API key for this provider.");
      keyInputRef.current?.focus();
      return;
    }

    setSaving(true);
    setError(null);
    try {
      await onSave({
        provider: preset.label,
        base_url: trimmedBase,
        model: trimmedModel,
        protocol,
        api_key: rawKey,
        keep_existing_key: Boolean(!rawKey && sameSavedBaseAndProtocol),
      });
      setApiKey("");
    } catch (saveError) {
      setError(errorMessage(saveError));
      keyInputRef.current?.focus();
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="key-setup" aria-labelledby={`${fieldId}-title`}>
      <div className="key-setup-mark" aria-hidden="true">
        <KeyRound size={22} />
      </div>
      <h2 id={`${fieldId}-title`}>{isSettings ? "AI provider settings" : "Connect API"}</h2>
      <p className="key-setup-copy">
        {isSettings
          ? "Update your AI provider, model, or endpoint. Leave the API key blank to keep the saved key when the base URL and protocol are unchanged. Non-secret settings stay in the local proxy's "
          : "Choose your AI provider, model, and endpoint, then paste its API key. Non-secret settings are saved only to the local proxy's "}
        <code>proxy/.env</code>; the API key uses Windows Credential Manager when available. Nothing is bundled into this add-in.
      </p>

      <form className="key-form" onSubmit={handleSubmit} noValidate>
        <label className="key-label" htmlFor={`${fieldId}-provider`}>
          Provider
        </label>
        <select
          id={`${fieldId}-provider`}
          className="key-select"
          value={presetId}
          disabled={saving}
          onChange={(event) => handlePresetChange(event.target.value)}
        >
          {PROVIDER_PRESETS.map((option) => (
            <option key={option.id} value={option.id}>
              {option.label}
            </option>
          ))}
        </select>
        <p className="key-provider-note">{preset.description}</p>

        <label className="key-label" htmlFor={`${fieldId}-key`}>
          {keyOptional
            ? "API key (optional for local server)"
            : sameSavedBaseAndProtocol
              ? "API key (leave blank to keep the saved key)"
              : "API key"}
        </label>
        <div className="key-input-wrap">
          <input
            ref={keyInputRef}
            id={`${fieldId}-key`}
            className="key-input"
            type={visible ? "text" : "password"}
            value={apiKey}
            placeholder={
              keyOptional
                ? "Leave blank if your local server needs no key"
                : sameSavedBaseAndProtocol
                  ? "Leave blank to keep the saved key, or paste a new key"
                  : "Paste your API key…"
            }
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            disabled={saving}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? `${fieldId}-error` : undefined}
            onChange={(event) => {
              setApiKey(event.target.value);
              clearModelDiscovery();
              if (error) {
                setError(null);
              }
            }}
          />
          <button
            type="button"
            className="key-visibility"
            aria-label={visible ? "Hide API key" : "Show API key"}
            title={visible ? "Hide key" : "Show key"}
            disabled={saving}
            onClick={() => setVisible((current) => !current)}
          >
            {visible ? <EyeOff size={15} aria-hidden="true" /> : <Eye size={15} aria-hidden="true" />}
          </button>
        </div>

        <label className="key-label" htmlFor={`${fieldId}-model`}>
          Model ID
        </label>
        <div className="key-model-row">
          <input
            id={`${fieldId}-model`}
            className="key-text-input"
            type="text"
            value={model}
            placeholder={presetId === "lmstudio" ? "Model loaded in LM Studio" : "e.g. gpt-4.1-mini or llama3.2"}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            disabled={saving}
            onChange={(event) => {
              setModel(event.target.value);
              if (error) {
                setError(null);
              }
            }}
          />
          {onLoadModels ? (
            <button
              type="button"
              className="btn btn-secondary key-model-load"
              disabled={!canLoadModels || saving || loadingModels}
              title={
                canLoadModels
                  ? "Fetch available models from this provider using the API base URL and key above"
                  : "Enter the API base URL and API key first"
              }
              onClick={() => void handleLoadModels()}
            >
              {loadingModels ? <span className="spinner spinner-small" aria-hidden="true" /> : null}
              {loadingModels ? "Loading…" : "Load models"}
            </button>
          ) : null}
        </div>
        {modelsError ? (
          <p className="key-error" role="alert">
            {modelsError}
          </p>
        ) : null}
        {modelsMessage ? (
          <p className="key-models-status" role="status">
            {modelsMessage}
          </p>
        ) : null}
        {modelOptions.length > 0 ? (
          <>
            <label className="key-label" htmlFor={`${fieldId}-model-select`}>
              Available models
            </label>
            <select
              id={`${fieldId}-model-select`}
              className="key-select"
              value={modelOptions.includes(model) ? model : ""}
              disabled={saving || loadingModels}
              onChange={(event) => {
                const selected = event.target.value;
                if (selected) {
                  setModel(selected);
                  if (error) {
                    setError(null);
                  }
                }
              }}
            >
              <option value="">Select a model…</option>
              {modelOptions.map((modelId) => (
                <option key={modelId} value={modelId}>
                  {modelId}
                </option>
              ))}
            </select>
            <p className="key-field-hint">
              Choose a model from the provider list, or edit the Model ID above manually.
            </p>
          </>
        ) : null}

        <label className="key-label" htmlFor={`${fieldId}-base-url`}>
          API base URL
        </label>
        <input
          id={`${fieldId}-base-url`}
          className="key-text-input"
          type="url"
          value={baseUrl}
          placeholder={protocol === "messages" ? "https://api.anthropic.com/v1" : "https://api.openai.com/v1"}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          disabled={saving}
          onChange={(event) => {
            setBaseUrl(event.target.value);
            clearModelDiscovery();
            if (error) {
              setError(null);
            }
          }}
        />
        <p className="key-field-hint">
          {protocol === "messages"
            ? "Anthropic-compatible Messages endpoint. The proxy appends /messages."
            : "OpenAI-compatible Chat Completions endpoint. The proxy appends /chat/completions."}
        </p>

        {error ? (
          <p className="key-error" id={`${fieldId}-error`} role="alert">
            {error}
          </p>
        ) : null}

        {onTestConnection ? (
          <div className="key-test-row">
            <button
              type="button"
              className="btn btn-secondary key-test"
              disabled={saving || testingConnection}
              title="Tests the currently saved provider settings with a tiny request"
              onClick={onTestConnection}
            >
              {testingConnection ? <span className="spinner spinner-small" aria-hidden="true" /> : null}
              {testingConnection ? "Testing…" : "Test connection"}
            </button>
            {connectionTestResult ? (
              <span
                className={`key-test-result ${connectionTestResult.ok ? "is-ok" : "is-failed"}`}
                role="status"
                title={connectionTestResult.message}
              >
                {connectionTestResult.message}
              </span>
            ) : null}
          </div>
        ) : null}

        <div className="key-actions">
          <button type="submit" className="btn btn-primary key-save" disabled={saving || !canSave}>
            {saving ? <span className="spinner spinner-small spinner-on-accent" aria-hidden="true" /> : null}
            {saving ? "Saving…" : isSettings ? "Save changes" : "Save & connect"}
          </button>
          {onCancel ? (
            <button
              type="button"
              className="btn btn-secondary key-cancel"
              disabled={saving}
              onClick={onCancel}
            >
              Cancel
            </button>
          ) : null}
        </div>
      </form>

      <p className="key-setup-foot">
        Works with OpenAI-compatible or Anthropic-compatible APIs, remote or local. Model names above are starting
        suggestions and can be edited. Your key stays on this computer.
      </p>
    </section>
  );
}
