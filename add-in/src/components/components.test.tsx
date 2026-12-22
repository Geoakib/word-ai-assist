// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { WordCapabilities } from "../office/capabilities";
import type { ChatMessage, ProposalRecord, ProviderConfigInput } from "../types";
import { ChatThread } from "./ChatThread";
import { KeySetupCard } from "./KeySetupCard";
import { ProposalCard } from "./ProposalCard";

afterEach(() => {
  cleanup();
});

const capabilities: WordCapabilities = {
  hostDetected: true,
  paragraphRanges: true,
  comments: true,
  trackChanges: true,
};

const pendingReplacement: ProposalRecord = {
  id: "proposal-1",
  target_scope: "selection",
  original_excerpt: "The old sentence.",
  proposed_text: "The new sentence.",
  rationale: "Tighter wording.",
  mode_hint: "track_changes",
  state: "pending",
};

function renderProposal(overrides: Partial<ProposalRecord> = {}, applyMode: "track_changes" | "comments" | "diff_preview" = "diff_preview") {
  const onApply = vi.fn();
  const onReject = vi.fn();
  const onCopy = vi.fn(async () => true);
  const proposal = { ...pendingReplacement, ...overrides };
  const result = render(
    <ProposalCard
      proposal={proposal}
      index={0}
      applyMode={applyMode}
      capabilities={capabilities}
      actionsDisabled={false}
      onApply={onApply}
      onReject={onReject}
      onCopy={onCopy}
    />,
  );
  return { ...result, proposal, onApply, onReject, onCopy };
}

describe("ProposalCard modes and actions", () => {
  it("offers Accept, Apply as Comment, Copy, and Reject in Diff Preview", () => {
    const { onApply, onReject } = renderProposal();
    expect(screen.getByRole("button", { name: /Accept/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Apply as Comment/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Copy/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Accept/ }));
    expect(onApply).toHaveBeenCalledWith(false);
    fireEvent.click(screen.getByRole("button", { name: /Reject/ }));
    expect(onReject).toHaveBeenCalledTimes(1);
  });

  it("disables accept and comment actions for a permanent multi-cell table-range error", () => {
    const { onReject } = renderProposal({
      state: "error",
      error:
        "This selection spans multiple table cells. Word cannot replace or comment on a multi-cell table range with plain text, so nothing was changed. Select the text inside one table cell (or outside the table), then run the request again.",
      errorCode: "TABLE_SELECTION",
    });
    const unavailable = screen.getByRole("button", { name: "Unavailable" }) as HTMLButtonElement;
    expect(unavailable.disabled).toBe(true);
    expect(unavailable.getAttribute("title")).toContain("spans multiple table cells");
    expect(screen.queryByRole("button", { name: /Apply as Comment/ })).toBeNull();
    expect(screen.getByText(/spans multiple table cells/)).toBeTruthy();
    const reject = screen.getByRole("button", { name: /Reject/ }) as HTMLButtonElement;
    expect(reject.disabled).toBe(false);
    fireEvent.click(reject);
    expect(onReject).toHaveBeenCalledTimes(1);
  });

  it("allows editing proposed text before accepting and sends the edited version", () => {
    const { onApply } = renderProposal();
    fireEvent.click(screen.getByRole("button", { name: /^Edit$/ }));
    const editor = screen.getByLabelText(/Edit proposed text for suggestion 1/) as HTMLTextAreaElement;
    expect(editor.value).toBe("The new sentence.");
    fireEvent.change(editor, { target: { value: "The manually revised sentence." } });
    fireEvent.click(screen.getByRole("button", { name: /^Accept$/ }));
    expect(onApply).toHaveBeenCalledWith(false, "The manually revised sentence.");
  });

  it("keeps an edit after Done editing and resets it with Reset", () => {
    renderProposal();
    fireEvent.click(screen.getByRole("button", { name: /^Edit$/ }));
    const editor = screen.getByLabelText(/Edit proposed text for suggestion 1/) as HTMLTextAreaElement;
    fireEvent.change(editor, { target: { value: "Revised draft text." } });
    fireEvent.click(screen.getByRole("button", { name: /Done editing/ }));
    expect(screen.queryByLabelText(/Edit proposed text for suggestion 1/)).toBeNull();
    expect(screen.getByRole("button", { name: "Reset" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Reset" }));
    expect(screen.queryByRole("button", { name: "Reset" })).toBeNull();
  });

  it("renders positional insertions with the anchor unchanged and only new text marked added", () => {
    const before = renderProposal({
      target_scope: "insert_before",
      original_excerpt: "T2Table Sex",
      proposed_text: "Table 2. Distribution of respondents by sex (n = 376). ",
    });
    const inlineBefore = before.container.querySelector(".diff-inline");
    expect(inlineBefore?.querySelector("del")).toBeNull();
    expect(inlineBefore?.querySelector("ins")?.textContent).toBe(
      "Table 2. Distribution of respondents by sex (n = 376). ",
    );
    expect(inlineBefore?.textContent).toBe(
      "Table 2. Distribution of respondents by sex (n = 376). T2Table Sex",
    );
    cleanup();

    const after = renderProposal({
      target_scope: "insert_after",
      original_excerpt: "T2Table Sex",
      proposed_text: " Distribution of respondents",
    });
    const inlineAfter = after.container.querySelector(".diff-inline");
    expect(inlineAfter?.querySelector("del")).toBeNull();
    expect(inlineAfter?.textContent).toBe("T2Table Sex Distribution of respondents");
  });

  it("shows formatting badges and a formatting-only note without marking unchanged text as removed", () => {
    const { onApply, container } = renderProposal({
      original_excerpt: "1. = Household Resident",
      proposed_text: "1. = Household Resident",
      formatting: { bold: true, style: "Heading2", alignment: "center" },
    });
    const formatting = screen.getByLabelText("Formatting changes");
    expect(formatting.textContent).toContain("Bold");
    expect(formatting.textContent).toContain("Style: Heading 2");
    expect(formatting.textContent).toContain("Alignment: Center");
    expect(screen.getByText("Text unchanged — only formatting will be applied.")).toBeTruthy();
    expect(container.querySelector("del")).toBeNull();
    const accept = screen.getByRole("button", { name: /^Accept$/ });
    expect(accept.getAttribute("title")).toContain("apply the formatting changes");
    fireEvent.click(accept);
    expect(onApply).toHaveBeenCalledWith(false);
  });

  it("explains formatting-only suggestions in Comment only mode", () => {
    renderProposal(
      {
        original_excerpt: "The old sentence.",
        proposed_text: "The old sentence.",
        formatting: { italic: true },
      },
      "comments",
    );
    expect(screen.getByText(/Comment only describes this formatting/)).toBeTruthy();
    const accept = screen.getByRole("button", { name: /Accept/ });
    expect(accept.getAttribute("title")).toContain("describing the formatting suggestion");
  });

  it("shows formatting badges alongside a text change and formatting-specific result text", () => {
    renderProposal({ formatting: { bold: true } });
    expect(screen.getByLabelText("Formatting changes").textContent).toContain("Bold");
    expect(screen.queryByText(/Text unchanged/)).toBeNull();
    cleanup();

    renderProposal({
      original_excerpt: "The old sentence.",
      proposed_text: "The old sentence.",
      formatting: { bold: true },
      state: "applied",
    });
    expect(screen.getByText("Formatting applied to the document.")).toBeTruthy();
  });

  it("strips inline Markdown from the diff and shows inline formatting badges", () => {
    const { container } = renderProposal({
      original_excerpt: "The old sentence.",
      proposed_text: "The **new** *sentence*.",
    });
    const inline = container.querySelector(".diff-inline");
    expect(inline?.textContent).not.toContain("*");
    expect(inline?.textContent).toContain("new");
    const formatting = screen.getByLabelText("Formatting changes");
    expect(formatting.textContent).toContain("Inline bold");
    expect(formatting.textContent).toContain("Inline italic");
  });

  it("does not duplicate the comment action in Comment only mode", () => {
    renderProposal({}, "comments");
    expect(screen.queryByRole("button", { name: /Apply as Comment/ })).toBeNull();
    const accept = screen.getByRole("button", { name: /Accept/ });
    expect(accept.getAttribute("title")).toContain("add a Word comment");
  });

  it("blocks insertion Accept in Comment only mode with an explanation", () => {
    renderProposal(
      { target_scope: "insert_at_end", original_excerpt: "", proposed_text: "New paragraph." },
      "comments",
    );
    const accept = screen.getByRole("button", { name: /Accept/ }) as HTMLButtonElement;
    expect(accept.disabled).toBe(true);
    expect(screen.getByText(/Comment only cannot insert new text/)).toBeTruthy();
    expect((screen.getByRole("button", { name: /Reject/ }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("keeps focus on the Accept button while applying and moves it to the card afterward", () => {
    const props = {
      index: 0,
      applyMode: "diff_preview" as const,
      capabilities,
      actionsDisabled: false,
      onApply: vi.fn(),
      onReject: vi.fn(),
      onCopy: vi.fn(async () => true),
    };
    const { rerender } = render(<ProposalCard proposal={pendingReplacement} {...props} />);
    const accept = screen.getByRole("button", { name: /^Accept$/ });
    accept.focus();
    expect(document.activeElement).toBe(accept);

    const applying = { ...pendingReplacement, state: "applying" as const };
    rerender(<ProposalCard proposal={applying} {...props} />);
    const accepting = screen.getByRole("button", { name: /Accepting/ }) as HTMLButtonElement;
    expect(accepting.disabled).toBe(true);
    expect(document.activeElement).toBe(accepting);

    const applied = { ...pendingReplacement, state: "applied" as const, tracked: true };
    rerender(<ProposalCard proposal={applied} {...props} />);
    const article = screen.getByRole("article", { name: /Suggestion 1/ });
    expect(document.activeElement).toBe(article);
    expect(article.getAttribute("aria-label")).toContain("Applied as tracked change");
  });

  it("moves focus to the card after Reject removes the action buttons", () => {
    const props = {
      index: 0,
      applyMode: "diff_preview" as const,
      capabilities,
      actionsDisabled: false,
      onApply: vi.fn(),
      onReject: vi.fn(),
      onCopy: vi.fn(async () => true),
    };
    const { rerender } = render(<ProposalCard proposal={pendingReplacement} {...props} />);
    const reject = screen.getByRole("button", { name: /Reject/ });
    reject.focus();
    rerender(<ProposalCard proposal={{ ...pendingReplacement, state: "rejected" }} {...props} />);
    expect(document.activeElement).toBe(screen.getByRole("article", { name: /Suggestion 1/ }));
  });
});

function assistantMessage(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return {
    id: "message-1",
    role: "assistant",
    content: "Reply text.",
    createdAt: 0,
    status: "done",
    proposals: [],
    warnings: [],
    ...overrides,
  };
}

function renderThread(messages: ChatMessage[]) {
  const result = render(
    <ChatThread
      messages={messages}
      applyMode="diff_preview"
      capabilities={capabilities}
      actionsDisabled={false}
      onApplyProposal={vi.fn()}
      onRejectProposal={vi.fn()}
      onCopy={async () => true}
    />,
  );
  return result;
}

describe("ChatThread diagnostics and accessibility", () => {
  it("renders Regenerate only on the last assistant response and invokes it", () => {
    const onRegenerate = vi.fn();
    render(
      <ChatThread
        messages={[
          assistantMessage({ id: "assistant-1", content: "First reply." }),
          assistantMessage({ id: "assistant-2", content: "Second reply." }),
        ]}
        applyMode="diff_preview"
        capabilities={capabilities}
        actionsDisabled={false}
        onApplyProposal={vi.fn()}
        onRejectProposal={vi.fn()}
        onCopy={async () => true}
        onRegenerate={onRegenerate}
      />,
    );
    const buttons = screen.getAllByRole("button", { name: /Regenerate/ });
    expect(buttons).toHaveLength(1);
    const regenerate = buttons[0];
    if (regenerate) {
      fireEvent.click(regenerate);
    }
    expect(onRegenerate).toHaveBeenCalledTimes(1);
  });

  it("shows the request ID with an error message", () => {
    renderThread([
      assistantMessage({
        status: "error",
        error: "The AI provider rejected the API key (401).",
        requestId: "req-12345678",
      }),
    ]);
    expect(screen.getByText("req-12345678")).toBeTruthy();
    expect(screen.getByText(/Request ID:/)).toBeTruthy();
  });

  it("announces terminal proposal outcomes in a live region", () => {
    const pending = assistantMessage({ proposals: [pendingReplacement] });
    const { rerender } = renderThread([pending]);
    rerender(
      <ChatThread
        messages={[assistantMessage({ proposals: [{ ...pendingReplacement, state: "rejected" }] })]}
        applyMode="diff_preview"
        capabilities={capabilities}
        actionsDisabled={false}
        onApplyProposal={vi.fn()}
        onRejectProposal={vi.fn()}
        onCopy={async () => true}
      />,
    );
    return waitFor(() => {
      const live = document.querySelector(".sr-only[role='status']");
      expect(live?.textContent).toBe("Suggestion 1 rejected. The document is unchanged.");
    });
  });

  it("announces tracked and comment outcomes", () => {
    const pending = assistantMessage({ proposals: [pendingReplacement] });
    const { rerender } = renderThread([pending]);
    const renderWith = (proposal: ProposalRecord) =>
      rerender(
        <ChatThread
          messages={[assistantMessage({ proposals: [proposal] })]}
          applyMode="diff_preview"
          capabilities={capabilities}
          actionsDisabled={false}
          onApplyProposal={vi.fn()}
          onRejectProposal={vi.fn()}
          onCopy={async () => true}
        />,
      );
    renderWith({ ...pendingReplacement, state: "applied", tracked: true });
    return waitFor(() => {
      const live = document.querySelector(".sr-only[role='status']");
      expect(live?.textContent).toBe("Suggestion 1 applied as a tracked revision.");
    });
  });

  it("shows Accept all and Reject all only for multiple pending suggestions and invokes them", () => {
    const second: ProposalRecord = {
      ...pendingReplacement,
      id: "proposal-2",
      proposed_text: "A second proposed change.",
    };
    const onAcceptAll = vi.fn();
    const onRejectAll = vi.fn();
    const message = assistantMessage({ proposals: [pendingReplacement, second] });
    render(
      <ChatThread
        messages={[message]}
        applyMode="diff_preview"
        capabilities={capabilities}
        actionsDisabled={false}
        onApplyProposal={vi.fn()}
        onRejectProposal={vi.fn()}
        onCopy={async () => true}
        onAcceptAllProposals={onAcceptAll}
        onRejectAllProposals={onRejectAll}
      />,
    );
    expect(screen.getByText("2 of 2 suggestions awaiting review")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Accept all" }));
    fireEvent.click(screen.getByRole("button", { name: "Reject all" }));
    expect(onAcceptAll).toHaveBeenCalledWith("message-1");
    expect(onRejectAll).toHaveBeenCalledWith("message-1");
  });

  it("hides batch controls for a single suggestion and disables them while editing", () => {
    const second: ProposalRecord = {
      ...pendingReplacement,
      id: "proposal-2",
      proposed_text: "A second proposed change.",
    };
    const { rerender } = render(
      <ChatThread
        messages={[assistantMessage({ proposals: [pendingReplacement] })]}
        applyMode="diff_preview"
        capabilities={capabilities}
        actionsDisabled={false}
        onApplyProposal={vi.fn()}
        onRejectProposal={vi.fn()}
        onCopy={async () => true}
        onAcceptAllProposals={vi.fn()}
        onRejectAllProposals={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button", { name: "Accept all" })).toBeNull();

    rerender(
      <ChatThread
        messages={[assistantMessage({ proposals: [pendingReplacement, second] })]}
        applyMode="diff_preview"
        capabilities={capabilities}
        actionsDisabled={false}
        onApplyProposal={vi.fn()}
        onRejectProposal={vi.fn()}
        onCopy={async () => true}
        onAcceptAllProposals={vi.fn()}
        onRejectAllProposals={vi.fn()}
      />,
    );
    const editButtons = screen.getAllByRole("button", { name: /^Edit$/ });
    const firstEdit = editButtons[0];
    expect(firstEdit).toBeTruthy();
    if (firstEdit) {
      fireEvent.click(firstEdit);
    }
    expect((screen.getByRole("button", { name: "Accept all" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: /Done editing/ }));
    expect((screen.getByRole("button", { name: "Accept all" }) as HTMLButtonElement).disabled).toBe(false);
  });
});

describe("KeySetupCard validation and key handling", () => {
  const onSave = vi.fn(async () => ({ warning: null }));

  it("preserves a typed API key when switching provider presets", () => {
    render(<KeySetupCard onSave={onSave} />);
    const keyInput = screen.getByLabelText(/^API key$/) as HTMLInputElement;
    fireEvent.change(keyInput, { target: { value: "typed-key-123456" } });
    fireEvent.change(screen.getByLabelText("Provider"), { target: { value: "anthropic" } });
    expect((screen.getByLabelText(/^API key$/) as HTMLInputElement).value).toBe("typed-key-123456");
  });

  it("requires a key after changing a local preset to a remote base URL", () => {
    render(<KeySetupCard onSave={onSave} />);
    fireEvent.change(screen.getByLabelText("Provider"), { target: { value: "ollama" } });
    expect(screen.getByLabelText(/API key \(optional for local server\)/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("API base URL"), {
      target: { value: "https://api.example.test/v1" },
    });
    const keyInput = screen.getByLabelText(/^API key$/) as HTMLInputElement;
    const save = screen.getByRole("button", { name: "Save & connect" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(keyInput, { target: { value: "remote-key-123456" } });
    expect(save.disabled).toBe(false);
  });

  it("allows saving unchanged settings with a blank key by sending keep_existing_key", async () => {
    const save = vi.fn(async (_config: ProviderConfigInput) => ({ warning: null }));
    render(
      <KeySetupCard
        variant="settings"
        onSave={save}
        onCancel={vi.fn()}
        initialConfig={{
          provider: "Custom",
          base_url: "https://api.example.test/v1",
          model: "existing-model",
          protocol: "chat",
          has_saved_key: true,
        }}
      />,
    );
    expect(screen.getByLabelText(/leave blank to keep the saved key/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
    expect(save.mock.calls[0]?.[0]).toMatchObject({
      base_url: "https://api.example.test/v1",
      model: "existing-model",
      api_key: "",
      keep_existing_key: true,
    });
  });

  it("requires a key when the saved settings base URL changes", () => {
    render(
      <KeySetupCard
        variant="settings"
        onSave={onSave}
        onCancel={vi.fn()}
        initialConfig={{
          provider: "Custom",
          base_url: "https://api.example.test/v1",
          model: "existing-model",
          protocol: "chat",
          has_saved_key: true,
        }}
      />,
    );
    fireEvent.change(screen.getByLabelText("API base URL"), {
      target: { value: "https://other.example.test/v1" },
    });
    expect(screen.getByLabelText(/^API key$/)).toBeTruthy();
    const saveButton = screen.getByRole("button", { name: "Save changes" }) as HTMLButtonElement;
    expect(saveButton.disabled).toBe(true);
  });

  it("loads models from the form credentials and lets the user select one", async () => {
    const onLoadModels = vi.fn(async () => ({
      ok: true,
      models: ["gpt-4.1-mini", "gpt-4.1"],
    }));
    render(<KeySetupCard onSave={onSave} onLoadModels={onLoadModels} />);
    const loadButton = screen.getByRole("button", { name: "Load models" }) as HTMLButtonElement;
    expect(loadButton.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText(/^API key$/), { target: { value: "typed-key-123456" } });
    expect(loadButton.disabled).toBe(false);
    fireEvent.click(loadButton);
    await waitFor(() => expect(onLoadModels).toHaveBeenCalledTimes(1));
    expect(onLoadModels).toHaveBeenCalledWith({
      base_url: "https://api.openai.com/v1",
      protocol: "chat",
      api_key: "typed-key-123456",
      keep_existing_key: false,
    });

    const select = (await screen.findByLabelText("Available models")) as HTMLSelectElement;
    expect(select.value).toBe("gpt-4.1-mini");
    expect(screen.getByText(/Loaded 2 models/)).toBeTruthy();
    fireEvent.change(select, { target: { value: "gpt-4.1" } });
    expect((screen.getByLabelText("Model ID") as HTMLInputElement).value).toBe("gpt-4.1");
  });

  it("auto-selects the first returned model when the current Model ID is not available", async () => {
    const onLoadModels = vi.fn(async () => ({
      ok: true,
      models: ["provider-model-a", "provider-model-b"],
    }));
    render(<KeySetupCard onSave={onSave} onLoadModels={onLoadModels} />);
    fireEvent.change(screen.getByLabelText(/^API key$/), { target: { value: "typed-key-123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Load models" }));
    await waitFor(() => {
      expect((screen.getByLabelText("Model ID") as HTMLInputElement).value).toBe("provider-model-a");
    });
    expect(screen.getByText(/Selected "provider-model-a"/)).toBeTruthy();
    expect((screen.getByLabelText("Available models") as HTMLSelectElement).value).toBe("provider-model-a");
  });

  it("shows a manual-entry fallback when the provider does not return models", async () => {
    const onLoadModels = vi.fn(async () => ({
      ok: false,
      models: [],
      code: "models_unavailable",
      message: "The provider does not expose a model-list endpoint (/models). Enter the Model ID manually.",
    }));
    render(<KeySetupCard onSave={onSave} onLoadModels={onLoadModels} />);
    fireEvent.change(screen.getByLabelText(/^API key$/), { target: { value: "typed-key-123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Load models" }));
    expect(await screen.findByText(/does not expose a model-list endpoint/)).toBeTruthy();
    expect(screen.queryByLabelText("Available models")).toBeNull();
    const modelInput = screen.getByLabelText("Model ID") as HTMLInputElement;
    expect(modelInput.value).toBe("gpt-4.1-mini");
    fireEvent.change(modelInput, { target: { value: "custom/manual-model" } });
    expect(modelInput.value).toBe("custom/manual-model");
  });

  it("loads models with the saved key when settings are unchanged and clears the list on base URL edits", async () => {
    const onLoadModels = vi.fn(async () => ({
      ok: true,
      models: ["existing-model", "other-model"],
    }));
    render(
      <KeySetupCard
        variant="settings"
        onSave={onSave}
        onLoadModels={onLoadModels}
        initialConfig={{
          provider: "Custom",
          base_url: "https://api.example.test/v1",
          model: "existing-model",
          protocol: "chat",
          has_saved_key: true,
        }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Load models" }));
    await waitFor(() => expect(onLoadModels).toHaveBeenCalledTimes(1));
    expect(onLoadModels).toHaveBeenCalledWith({
      base_url: "https://api.example.test/v1",
      protocol: "chat",
      api_key: "",
      keep_existing_key: true,
    });
    expect(await screen.findByLabelText("Available models")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("API base URL"), {
      target: { value: "https://other.example.test/v1" },
    });
    expect(screen.queryByLabelText("Available models")).toBeNull();
  });

  it("renders and invokes the Test connection control for saved settings", () => {
    const onTest = vi.fn();
    render(
      <KeySetupCard
        variant="settings"
        onSave={onSave}
        onTestConnection={onTest}
        testingConnection={false}
        connectionTestResult={{ ok: false, message: "The AI provider rejected the API key (401)." }}
        initialConfig={{
          provider: "Custom",
          base_url: "https://api.example.test/v1",
          model: "existing-model",
          protocol: "chat",
          has_saved_key: true,
        }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Test connection" }));
    expect(onTest).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/rejected the API key/)).toBeTruthy();
  });
});
