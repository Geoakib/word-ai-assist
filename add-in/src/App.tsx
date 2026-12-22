import { RotateCcw, Settings as SettingsIcon } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  getHealth,
  listProviderModels,
  PROXY_URL,
  saveProviderConfig,
  streamAssistant,
  testProviderConnection,
} from "./api/proxyClient";
import { ChatThread } from "./components/ChatThread";
import { Composer } from "./components/Composer";
import { ControlsBar } from "./components/ControlsBar";
import { KeySetupCard } from "./components/KeySetupCard";
import { copyToClipboard, createId } from "./lib/ids";
import { applyOptionsForMode, describeContextMeta, describePendingContext } from "./lib/format";
import { isLocalBaseUrl } from "./lib/providers";
import { parseSession, serializeSession, SESSION_STORAGE_KEY } from "./lib/sessionPersistence";
import { QUICK_ACTIONS, type QuickAction } from "./lib/quickActions";
import { applyProposal, DocumentEditError } from "./office/appliers";
import {
  defaultApplyMode,
  detectCapabilities,
  isApplyModeSupported,
} from "./office/capabilities";
import { extractContext } from "./office/contextBuilder";
import { errorMessage, isAbortError } from "./office/text";
import type {
  ApplyMode,
  BuiltContext,
  ChatMessage,
  ChatTurn,
  ContextMeta,
  HealthResponse,
  MessageWarning,
  ProposalRecord,
  ProviderConfigInput,
  ProviderTestResult,
  RequestKind,
  ScopeMode,
} from "./types";

interface ConnectionTestState {
  status: "idle" | "testing" | "ok" | "failed";
  message: string | null;
  fingerprint: string;
}

function providerFingerprint(
  health: Pick<HealthResponse, "provider" | "model" | "protocol" | "upstream_base_url">,
): string {
  return [health.provider, health.model, health.protocol, health.upstream_base_url].join("|");
}

interface OfficeHostState {
  ready: boolean;
  word: boolean;
}

function useOfficeHost(): OfficeHostState {
  const [state, setState] = useState<OfficeHostState>({ ready: false, word: false });

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const finish = (word: boolean) => {
      if (cancelled) {
        return;
      }
      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
      setState({ ready: true, word });
    };

    if (typeof Office === "undefined") {
      finish(false);
      return;
    }

    try {
      Office.onReady((info) => {
        finish(info.host === Office.HostType.Word);
      });
    } catch {
      finish(false);
    }

    timer = window.setTimeout(() => {
      finish(typeof Word !== "undefined" && typeof Office !== "undefined");
    }, 6_000);

    return () => {
      cancelled = true;
      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
    };
  }, []);

  return state;
}

function toApiHistory(messages: ChatMessage[]): ChatTurn[] {
  const turns: ChatTurn[] = [];

  for (const message of messages) {
    let content: string;
    if (message.role === "assistant") {
      if (message.status === "error" || !message.content.trim()) {
        continue;
      }
      content = message.content.trim().slice(0, 32_000);
    } else {
      content = (message.userPrompt ?? message.content).trim().slice(0, 32_000);
      if (!content) {
        continue;
      }
    }
    const last = turns[turns.length - 1];
    if (last && last.role === message.role) {
      last.content = `${last.content}\n\n${content}`.slice(0, 32_000);
    } else {
      turns.push({ role: message.role, content });
    }
  }

  const recent = turns.slice(-12);
  while (recent[0]?.role === "assistant") {
    recent.shift();
  }
  return recent;
}

function createAssistantPlaceholder(applyMode: ApplyMode, kind: RequestKind): ChatMessage {
  return {
    id: createId("msg"),
    role: "assistant",
    content: "",
    createdAt: Date.now(),
    status: "streaming",
    proposals: [],
    warnings: [],
    applyMode,
    requestKind: kind,
  };
}

export default function App() {
  const office = useOfficeHost();
  const capabilities = useMemo(() => detectCapabilities(office.ready && office.word), [office.ready, office.word]);

  const [restoredSession] = useState(() => {
    try {
      return parseSession(window.sessionStorage.getItem(SESSION_STORAGE_KEY));
    } catch {
      return null;
    }
  });
  const [messages, setMessages] = useState<ChatMessage[]>(() => restoredSession?.messages ?? []);
  const messagesRef = useRef(messages);
  messagesRef.current = messages;

  const [draft, setDraft] = useState("");
  const [scope, setScope] = useState<ScopeMode>(() => restoredSession?.scope ?? "selection");
  const [applyMode, setApplyMode] = useState<ApplyMode>(() => restoredSession?.applyMode ?? "track_changes");
  const [sessionId, setSessionId] = useState(() => restoredSession?.sessionId ?? createId("session"));
  const [isStreaming, setIsStreaming] = useState(false);
  const [isApplying, setIsApplying] = useState(false);
  const busy = isStreaming || isApplying;
  const busyRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [setupNotice, setSetupNotice] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [connectionTest, setConnectionTest] = useState<ConnectionTestState>({
    status: "idle",
    message: null,
    fingerprint: "",
  });

  useEffect(() => {
    if (!office.ready) {
      return;
    }
    setApplyMode((current) => (isApplyModeSupported(current, capabilities) ? current : defaultApplyMode(capabilities)));
  }, [office.ready, capabilities]);

  const refreshHealth = useCallback(async () => {
    setHealthLoading(true);
    try {
      const result = await getHealth();
      setHealth(result);
      setHealthError(null);
      setConnectionTest((current) => {
        if (current.status === "idle" || current.fingerprint === providerFingerprint(result)) {
          return current;
        }
        return { status: "idle", message: null, fingerprint: "" };
      });
    } catch (error) {
      setHealth(null);
      setHealthError(errorMessage(error));
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshHealth();
  }, [refreshHealth]);

  useEffect(() => {
    if (busy) {
      return;
    }
    try {
      const serialized = serializeSession({ sessionId, scope, applyMode, messages });
      if (serialized) {
        window.sessionStorage.setItem(SESSION_STORAGE_KEY, serialized);
      } else {
        window.sessionStorage.removeItem(SESSION_STORAGE_KEY);
      }
    } catch {
      // Session storage can be unavailable or full; persistence is best-effort.
    }
  }, [messages, sessionId, scope, applyMode, busy]);

  const updateMessage = useCallback((messageId: string, updater: (message: ChatMessage) => ChatMessage) => {
    setMessages((previous) => previous.map((message) => (message.id === messageId ? updater(message) : message)));
  }, []);

  const updateProposal = useCallback(
    (messageId: string, proposalId: string, updater: (proposal: ProposalRecord) => ProposalRecord) => {
      setMessages((previous) =>
        previous.map((message) =>
          message.id === messageId
            ? {
                ...message,
                proposals: message.proposals?.map((proposal) =>
                  proposal.id === proposalId ? updater(proposal) : proposal,
                ),
              }
            : message,
        ),
      );
    },
    [],
  );

  async function runRequest(request: {
    kind: RequestKind;
    displayText: string;
    prompt: string;
    quickActionLabel: string | null;
    regenerate?: boolean;
  }): Promise<void> {
    if (busyRef.current || !office.word) {
      return;
    }

    const currentMessages = messagesRef.current;
    let kind = request.kind;
    let prompt = request.prompt;
    let quickActionLabel = request.quickActionLabel;
    let preserveUserIndex: number | null = null;
    let userMessage: ChatMessage | null = null;
    if (request.regenerate) {
      let lastUserIndex = currentMessages.length - 1;
      while (lastUserIndex >= 0 && currentMessages[lastUserIndex]?.role !== "user") {
        lastUserIndex -= 1;
      }
      const lastUser = lastUserIndex >= 0 ? currentMessages[lastUserIndex] : undefined;
      if (!lastUser) {
        return;
      }
      kind = lastUser.requestKind ?? "chat";
      prompt = (lastUser.userPrompt ?? lastUser.content).trim();
      quickActionLabel = lastUser.quickActionLabel ?? null;
      preserveUserIndex = lastUserIndex;
      if (!prompt) {
        return;
      }
    } else {
      userMessage = {
        id: createId("msg"),
        role: "user",
        content: request.displayText,
        userPrompt: prompt,
        createdAt: Date.now(),
        requestKind: kind,
        quickActionLabel,
      };
    }

    busyRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;
    const scopeAtSend = scope;
    const modeAtSend = applyMode;
    const assistantMessage = createAssistantPlaceholder(modeAtSend, kind);
    const assistantId = assistantMessage.id;
    const historySource =
      preserveUserIndex !== null ? currentMessages.slice(0, preserveUserIndex) : currentMessages;
    const apiMessages: ChatTurn[] = [...toApiHistory(historySource), { role: "user", content: prompt }];
    let streamDone = false;
    let streamErrored = false;

    setDraft("");
    setIsStreaming(true);
    if (preserveUserIndex !== null) {
      setMessages((previous) => [...previous.slice(0, preserveUserIndex! + 1), assistantMessage]);
    } else if (userMessage) {
      const userMessageToAppend = userMessage;
      setMessages((previous) => [...previous, userMessageToAppend, assistantMessage]);
    }

    try {
      let built: BuiltContext;
      try {
        built = await extractContext(scopeAtSend);
      } catch (error) {
        if (controller.signal.aborted) {
          updateMessage(assistantId, (message) => ({ ...message, status: "stopped" }));
        } else {
          updateMessage(assistantId, (message) => ({
            ...message,
            status: "error",
            error: `Could not read the Word document: ${errorMessage(error)}`,
          }));
        }
        return;
      }

      if (controller.signal.aborted) {
        updateMessage(assistantId, (message) => ({ ...message, status: "stopped" }));
        return;
      }

      const contextWarnings: MessageWarning[] = built.warnings.map((message, index) => ({
        code: `context_${index}`,
        message,
      }));
      updateMessage(assistantId, (message) => ({
        ...message,
        snapshot: built.snapshot,
        contextNote: describePendingContext(built.stats),
        warnings: contextWarnings,
      }));

      try {
        await streamAssistant({
          kind,
          sessionId,
          messages: apiMessages,
          context: built.payload,
          quickAction: quickActionLabel,
          signal: controller.signal,
          onEvent: (event) => {
            if (controller.signal.aborted) {
              return;
            }
            switch (event.type) {
              case "meta": {
                const meta: ContextMeta = event.context;
                updateMessage(assistantId, (message) => ({
                  ...message,
                  requestId: event.request_id,
                  contextMeta: meta,
                  contextNote: describeContextMeta(meta),
                }));
                break;
              }
              case "delta":
                updateMessage(assistantId, (message) => ({
                  ...message,
                  content: message.content + event.text,
                  activity: undefined,
                }));
                break;
              case "status":
                updateMessage(assistantId, (message) => ({ ...message, activity: event.message }));
                break;
              case "proposal": {
                const record: ProposalRecord = {
                  id: event.id,
                  target_scope: event.target_scope,
                  original_excerpt: event.original_excerpt,
                  proposed_text: event.proposed_text,
                  rationale: event.rationale,
                  mode_hint: event.mode_hint,
                  formatting: event.formatting,
                  state: "pending",
                };
                updateMessage(assistantId, (message) => ({
                  ...message,
                  proposals: [...(message.proposals ?? []), record],
                  activity: undefined,
                }));
                break;
              }
              case "warning":
                updateMessage(assistantId, (message) => ({
                  ...message,
                  warnings: [...(message.warnings ?? []), { code: event.code, message: event.message }],
                }));
                break;
              case "error":
                streamErrored = true;
                updateMessage(assistantId, (message) => ({
                  ...message,
                  status: "error",
                  error: event.message,
                  requestId: event.request_id ?? message.requestId,
                  activity: undefined,
                }));
                break;
              case "done":
                streamDone = true;
                updateMessage(assistantId, (message) => {
                  const dropped = event.dropped_proposals;
                  const warnings =
                    dropped > 0
                      ? [
                          ...(message.warnings ?? []),
                          {
                            code: "dropped_proposals",
                            message: `${dropped} duplicate or no-op suggestion${dropped === 1 ? "" : "s"} omitted.`,
                          },
                        ]
                      : message.warnings;
                  return {
                    ...message,
                    status: "done",
                    activity: undefined,
                    content: message.content.replace(/\s+$/, ""),
                    warnings,
                  };
                });
                break;
            }
          },
        });
      } catch (error) {
        if (isAbortError(error) || controller.signal.aborted) {
          updateMessage(assistantId, (message) => ({
            ...message,
            status: "stopped",
            activity: undefined,
            content: message.content.replace(/\s+$/, ""),
          }));
        } else {
          updateMessage(assistantId, (message) => ({
            ...message,
            status: "error",
            error: errorMessage(error),
            activity: undefined,
          }));
        }
        return;
      }

      if (!streamDone && !streamErrored) {
        updateMessage(assistantId, (message) =>
          controller.signal.aborted
            ? { ...message, status: "stopped", activity: undefined }
            : {
                ...message,
                status: "error",
                activity: undefined,
                error: "The connection ended before the response completed. Nothing was applied.",
              },
        );
        return;
      }
      if (streamErrored) {
        return;
      }

      setIsStreaming(false);
      abortRef.current = null;
    } finally {
      setIsStreaming(false);
      setIsApplying(false);
      abortRef.current = null;
      busyRef.current = false;
    }
  }

  function handleSend() {
    const trimmed = draft.trim();
    if (!trimmed || busyRef.current) {
      return;
    }
    void runRequest({ kind: "chat", displayText: trimmed, prompt: trimmed, quickActionLabel: null });
  }

  function handleQuickAction(action: QuickAction) {
    if (busyRef.current) {
      return;
    }
    const extra = draft.trim();
    const prompt = extra ? `${action.prompt}\n\nAdditional instruction from the writer: ${extra}` : action.prompt;
    const displayText = extra ? `${action.label}: ${extra}` : action.label;
    void runRequest({ kind: "edit", displayText, prompt, quickActionLabel: action.label });
  }

  function handleRegenerate() {
    if (busyRef.current) {
      return;
    }
    void runRequest({
      kind: "chat",
      displayText: "",
      prompt: "",
      quickActionLabel: null,
      regenerate: true,
    });
  }

  function handleStop() {
    abortRef.current?.abort();
  }

  function handleReset() {
    if (busyRef.current) {
      return;
    }
    abortRef.current?.abort();
    setMessages([]);
    setDraft("");
    setSessionId(createId("session"));
  }

  async function handleApplyProposal(
    messageId: string,
    proposalId: string,
    asComment: boolean,
    editedProposedText?: string,
  ): Promise<void> {
    if (busyRef.current) {
      return;
    }
    const message = messagesRef.current.find((item) => item.id === messageId);
    const proposal = message?.proposals?.find((item) => item.id === proposalId);
    if (!message || !proposal || !message.snapshot) {
      return;
    }

    const effectiveProposal =
      editedProposedText !== undefined ? { ...proposal, proposed_text: editedProposedText } : proposal;
    busyRef.current = true;
    setIsApplying(true);
    updateProposal(messageId, proposalId, (current) => ({
      ...current,
      proposed_text: effectiveProposal.proposed_text,
      state: "applying",
      error: undefined,
      errorCode: undefined,
    }));
    try {
      const result = await applyProposal(effectiveProposal, message.snapshot, applyOptionsForMode(applyMode, asComment));
      updateProposal(messageId, proposalId, (current) => ({
        ...current,
        state: result.outcome === "commented" ? "commented" : "applied",
        tracked: result.tracked,
        error: undefined,
        errorCode: undefined,
      }));
    } catch (error) {
      updateProposal(messageId, proposalId, (current) => ({
        ...current,
        state: "error",
        error: errorMessage(error),
        errorCode: error instanceof DocumentEditError ? error.code : undefined,
      }));
    } finally {
      setIsApplying(false);
      busyRef.current = false;
    }
  }

  function handleUpdateProposalText(messageId: string, proposalId: string, text: string): void {
    updateProposal(messageId, proposalId, (current) => ({ ...current, proposed_text: text }));
  }

  function handleRejectProposal(messageId: string, proposalId: string): void {
    if (busyRef.current) {
      return;
    }
    updateProposal(messageId, proposalId, (current) => ({
      ...current,
      state: "rejected",
      error: undefined,
    }));
  }

  function handleRejectAllProposals(messageId: string): void {
    if (busyRef.current) {
      return;
    }
    updateMessage(messageId, (message) => ({
      ...message,
      proposals: message.proposals?.map((proposal) =>
        proposal.state === "pending" || proposal.state === "error"
          ? { ...proposal, state: "rejected" as const, error: undefined }
          : proposal,
      ),
    }));
  }

  async function handleAcceptAllProposals(messageId: string): Promise<void> {
    if (busyRef.current) {
      return;
    }
    const message = messagesRef.current.find((item) => item.id === messageId);
    if (!message?.snapshot) {
      return;
    }
    const pendingProposals = (message.proposals ?? []).filter(
      (proposal) => proposal.state === "pending" || proposal.state === "error",
    );
    if (pendingProposals.length === 0) {
      return;
    }

    busyRef.current = true;
    setIsApplying(true);
    try {
      for (const proposal of pendingProposals) {
        updateProposal(messageId, proposal.id, (current) => ({
          ...current,
          state: "applying",
          error: undefined,
          errorCode: undefined,
        }));
        try {
          const result = await applyProposal(proposal, message.snapshot, applyOptionsForMode(applyMode, false));
          updateProposal(messageId, proposal.id, (current) => ({
            ...current,
            state: result.outcome === "commented" ? "commented" : "applied",
            tracked: result.tracked,
            error: undefined,
            errorCode: undefined,
          }));
        } catch (error) {
          updateProposal(messageId, proposal.id, (current) => ({
            ...current,
            state: "error",
            error: errorMessage(error),
            errorCode: error instanceof DocumentEditError ? error.code : undefined,
          }));
        }
      }
    } finally {
      setIsApplying(false);
      busyRef.current = false;
    }
  }

  async function runConnectionTest(fingerprintTarget?: string): Promise<void> {
    const fingerprint = fingerprintTarget ?? (health ? providerFingerprint(health) : "");
    if (!fingerprint) {
      return;
    }
    setConnectionTest({ status: "testing", message: null, fingerprint });
    try {
      const result: ProviderTestResult = await testProviderConnection();
      setConnectionTest({
        status: result.ok ? "ok" : "failed",
        message: result.message,
        fingerprint,
      });
    } catch (error) {
      setConnectionTest({
        status: "failed",
        message: errorMessage(error),
        fingerprint,
      });
    }
  }

  async function handleSaveProvider(config: ProviderConfigInput) {
    const result = await saveProviderConfig(config);
    const notices: string[] = [];
    if (result.warning) {
      notices.push(result.warning);
    } else if (result.keyStorage === "env") {
      notices.push(
        "The API key was stored in plaintext proxy/.env because secure storage was unavailable. Keep that file private or re-enable Windows Credential Manager.",
      );
    }
    setSetupNotice(notices.length > 0 ? notices.join(" ") : null);
    let freshHealth: HealthResponse | null = null;
    try {
      const fresh = await getHealth();
      freshHealth = fresh;
      setHealth(fresh);
      setHealthError(null);
    } catch {
      setHealth((current) =>
        current
          ? {
              ...current,
              provider: config.provider,
              model: config.model,
              protocol: config.protocol,
              upstream_base_url: config.base_url,
              provider_configured: true,
              api_key_configured:
                Boolean(config.api_key) || Boolean(config.keep_existing_key && current.api_key_configured),
              requires_api_key: !isLocalBaseUrl(config.base_url),
            }
          : current,
      );
    }
    setSettingsOpen(false);
    if (freshHealth) {
      void runConnectionTest(providerFingerprint(freshHealth));
    }
    return result;
  }

  const testFingerprint = health ? providerFingerprint(health) : "";
  const testCurrent = connectionTest.status !== "idle" && connectionTest.fingerprint === testFingerprint;
  const healthState = healthLoading && !health && !healthError
    ? { tone: "loading" as const, text: "Connecting to local proxy…" }
    : healthError
      ? { tone: "error" as const, text: "Proxy offline · click to retry" }
      : health && !health.provider_configured
        ? {
            tone: "warn" as const,
            text:
              health.upstream_base_url && health.model && health.requires_api_key && !health.api_key_configured
                ? "Proxy online · API key missing"
                : "Proxy online · Connect API",
          }
        : health
          ? testCurrent && connectionTest.status === "testing"
            ? { tone: "loading" as const, text: "Testing connection…" }
            : testCurrent && connectionTest.status === "ok"
              ? { tone: "ok" as const, text: `Verified · ${health.model}` }
              : testCurrent && connectionTest.status === "failed"
                ? { tone: "error" as const, text: `Connection failed · ${health.model}` }
                : { tone: "warn" as const, text: `Configured · ${health.model}` }
          : { tone: "loading" as const, text: "Checking proxy…" };

  const hostReady = office.ready && office.word;
  const setupMissing = Boolean(health && !health.provider_configured);
  const showSetupCard = Boolean(health && (setupMissing || settingsOpen));
  const composerDisabled = !hostReady || setupMissing;
  let composerDisabledReason: string | null = null;
  if (!office.ready) {
    composerDisabledReason = "Checking for Microsoft Word…";
  } else if (!office.word) {
    composerDisabledReason = "Open this task pane inside Microsoft Word to edit.";
  } else if (setupMissing) {
    composerDisabledReason = "Use the Connect API card above to configure your AI provider and API key.";
  } else if (healthError && !health) {
    composerDisabledReason = `Proxy offline at ${PROXY_URL}. Click the status above to retry; sending may also reconnect.`;
  }

  const liveStatus = isStreaming
    ? "Generating a response."
    : isApplying
      ? "Applying suggestions to the document."
      : "";

  return (
    <div className="app" aria-busy={busy}>
      <header className="app-header">
        <div className="brand">
          <img className="brand-icon" src={`${import.meta.env.BASE_URL}assets/icon-64.png`} alt="" width={32} height={32} />
          <div className="brand-text">
            <h1>Word AI Assist</h1>
            <button
              type="button"
              className={`proxy-status tone-${healthState.tone}`}
              title={`${healthError ?? (health ? `${health.provider} · ${health.model || "no model"} via ${health.upstream_base_url || "not configured"} · ${PROXY_URL}${testCurrent && connectionTest.message ? ` · ${connectionTest.message}` : ""}` : PROXY_URL)} · Click to re-check`}
              aria-busy={healthLoading}
              onClick={() => void refreshHealth()}
            >
              <span className="status-dot" aria-hidden="true" />
              <span className="status-text">{healthState.text}</span>
            </button>
          </div>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="btn btn-ghost btn-small settings-button"
            disabled={busy || !health || setupMissing}
            title={setupMissing ? "Complete the Connect API card first" : settingsOpen ? "Close AI provider settings" : "AI provider settings"}
            aria-label="AI provider settings"
            aria-expanded={settingsOpen}
            onClick={() => setSettingsOpen((current) => !current)}
          >
            <SettingsIcon size={15} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn btn-ghost new-chat-button"
            disabled={busy || messages.length === 0}
            title="Clear the conversation and start a new session"
            onClick={handleReset}
          >
            <RotateCcw size={14} aria-hidden="true" />
            New chat
          </button>
        </div>
      </header>

      <ControlsBar
        scope={scope}
        applyMode={applyMode}
        capabilities={capabilities}
        disabled={busy || !hostReady}
        onScopeChange={setScope}
        onApplyModeChange={setApplyMode}
      />

      {office.ready && !office.word ? (
        <div className="host-banner" role="alert">
          <strong>Word host not detected.</strong> Open this task pane from Word Desktop (Home › Add-ins › AI Assist) so it
          can read your selection and apply edits.
        </div>
      ) : null}

      {setupNotice ? (
        <div className="key-notice" role="status">
          <span>{setupNotice}</span>
          <button
            type="button"
            className="btn btn-ghost btn-small"
            title="Dismiss this notice"
            onClick={() => setSetupNotice(null)}
          >
            Dismiss
          </button>
        </div>
      ) : null}

      {showSetupCard && health ? (
        <div className="key-setup-wrap">
          <KeySetupCard
            variant={setupMissing ? "setup" : "settings"}
            initialConfig={{
              provider: health.provider,
              base_url: health.upstream_base_url,
              model: health.model,
              protocol: health.protocol === "messages" ? "messages" : "chat",
              has_saved_key: health.api_key_configured,
            }}
            onSave={handleSaveProvider}
            onCancel={setupMissing ? undefined : () => setSettingsOpen(false)}
            onLoadModels={(config) => listProviderModels(config)}
            onTestConnection={
              !setupMissing && health.provider_configured
                ? () => {
                    void runConnectionTest(providerFingerprint(health));
                  }
                : undefined
            }
            testingConnection={testCurrent && connectionTest.status === "testing"}
            connectionTestResult={
              testCurrent && (connectionTest.status === "ok" || connectionTest.status === "failed")
                ? { ok: connectionTest.status === "ok", message: connectionTest.message ?? "" }
                : null
            }
          />
        </div>
      ) : null}

      <ChatThread
        messages={messages}
        applyMode={applyMode}
        capabilities={capabilities}
        actionsDisabled={busy}
        hideEmptyState={setupMissing}
        onApplyProposal={(messageId, proposalId, asComment, editedProposedText) =>
          void handleApplyProposal(messageId, proposalId, asComment, editedProposedText)
        }
        onRejectProposal={handleRejectProposal}
        onCopy={copyToClipboard}
        onUpdateProposalText={handleUpdateProposalText}
        onAcceptAllProposals={(messageId) => void handleAcceptAllProposals(messageId)}
        onRejectAllProposals={handleRejectAllProposals}
        onRegenerate={handleRegenerate}
      />

      <Composer
        draft={draft}
        onDraftChange={setDraft}
        onSend={handleSend}
        onStop={handleStop}
        onQuickAction={handleQuickAction}
        quickActions={QUICK_ACTIONS}
        streaming={isStreaming}
        busy={busy}
        applying={isApplying}
        disabled={composerDisabled}
        disabledReason={composerDisabledReason}
      />

      <div className="sr-only" aria-live="polite">
        {liveStatus}
      </div>
    </div>
  );
}
