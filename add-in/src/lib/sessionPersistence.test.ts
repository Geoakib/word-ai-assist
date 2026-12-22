import { describe, expect, it } from "vitest";

import type { ChatMessage, ContextSnapshot } from "../types";
import {
  MAX_SERIALIZED_SESSION_CHARS,
  parseSession,
  serializeSession,
} from "./sessionPersistence";

const snapshot: ContextSnapshot = {
  scope: "selection",
  selectionText: "The old sentence.",
  actualSelectionText: "The old sentence.",
  cursorParagraphText: "The old sentence.",
  capturedAt: 1,
};

function baseMessages(): ChatMessage[] {
  return [
    {
      id: "u1",
      role: "user",
      content: "Tighten this.",
      userPrompt: "Tighten this.",
      createdAt: 1,
      requestKind: "chat",
      quickActionLabel: null,
    },
    {
      id: "a1",
      role: "assistant",
      content: "Here is a tighter version.",
      createdAt: 2,
      status: "done",
      snapshot,
      applyMode: "diff_preview",
      proposals: [
        {
          id: "p1",
          target_scope: "selection",
          original_excerpt: "The old sentence.",
          proposed_text: "The new sentence.",
          rationale: "Tighter.",
          mode_hint: "track_changes",
          state: "pending",
        },
        {
          id: "p2",
          target_scope: "selection",
          original_excerpt: "Second old sentence.",
          proposed_text: "Second new sentence.",
          rationale: "Clearer.",
          mode_hint: "diff_preview",
          state: "applying",
        },
      ],
    },
  ];
}

describe("session persistence", () => {
  it("round-trips messages, pending proposals, session id, scope, and mode", () => {
    const raw = serializeSession({
      sessionId: "session-1",
      scope: "surrounding",
      applyMode: "track_changes",
      messages: baseMessages(),
    });
    expect(raw).not.toBeNull();
    const parsed = parseSession(raw);
    expect(parsed?.sessionId).toBe("session-1");
    expect(parsed?.scope).toBe("surrounding");
    expect(parsed?.applyMode).toBe("track_changes");
    expect(parsed?.messages).toHaveLength(2);
    expect(parsed?.messages[1]?.proposals?.[0]?.state).toBe("pending");
    expect(parsed?.messages[1]?.snapshot?.selectionText).toBe("The old sentence.");
  });

  it("preserves valid formatting specs across reloads", () => {
    const messages = baseMessages();
    const first = messages[1]?.proposals?.[0];
    if (first) {
      first.formatting = {
        bold: true,
        italic: false,
        style: "Heading2",
        alignment: "center",
        font_name: "Calibri",
        font_size: 11.5,
        font_color: "#FF0000",
      };
    }
    const raw = serializeSession({
      sessionId: "session-formatting",
      scope: "selection",
      applyMode: "diff_preview",
      messages,
    });
    const parsed = parseSession(raw);
    expect(parsed?.messages[1]?.proposals?.[0]?.formatting).toEqual({
      bold: true,
      italic: false,
      style: "Heading2",
      alignment: "center",
      font_name: "Calibri",
      font_size: 11.5,
      font_color: "#FF0000",
    });
  });

  it("strips invalid formatting properties from persisted proposals", () => {
    const messages = baseMessages();
    const first = messages[1]?.proposals?.[0];
    if (first) {
      (first as unknown as { formatting: unknown }).formatting = {
        bold: true,
        style: "NotAWordStyle",
        alignment: "justify",
        font_name: "   ",
        font_size: 999,
        font_color: "red",
        unexpected: true,
      };
    }
    const raw = serializeSession({
      sessionId: "session-formatting-invalid",
      scope: "selection",
      applyMode: "diff_preview",
      messages,
    });
    const parsed = parseSession(raw);
    expect(parsed?.messages[1]?.proposals?.[0]?.formatting).toEqual({ bold: true });
  });

  it("preserves proposal errorCode for permanent errors across reloads", () => {
    const messages = baseMessages();
    if (messages[1]?.proposals?.[0]) {
      messages[1].proposals[0] = {
        ...messages[1].proposals[0],
        state: "error",
        error: "This selection spans multiple table cells.",
        errorCode: "TABLE_SELECTION",
      };
    }
    const raw = serializeSession({
      sessionId: "session-error-code",
      scope: "selection",
      applyMode: "diff_preview",
      messages,
    });
    const parsed = parseSession(raw);
    const proposal = parsed?.messages[1]?.proposals?.[0];
    expect(proposal?.state).toBe("error");
    expect(proposal?.errorCode).toBe("TABLE_SELECTION");
  });

  it("normalizes interrupted streaming/applying states after reload", () => {
    const messages = baseMessages();
    if (messages[1]) {
      messages[1].status = "streaming";
    }
    const raw = serializeSession({
      sessionId: "session-2",
      scope: "selection",
      applyMode: "diff_preview",
      messages,
    });
    const parsed = parseSession(raw);
    const assistant = parsed?.messages[1];
    expect(assistant?.status).toBe("stopped");
    expect(assistant?.error).toContain("reloaded before this response completed");
    const applying = assistant?.proposals?.find((proposal) => proposal.id === "p2");
    expect(applying?.state).toBe("error");
    expect(applying?.error).toContain("reloaded while this suggestion was being applied");
  });

  it("marks pending proposals without a snapshot as unrecoverable errors", () => {
    const messages = baseMessages();
    if (messages[1]) {
      delete messages[1].snapshot;
    }
    const raw = serializeSession({
      sessionId: "session-3",
      scope: "selection",
      applyMode: "diff_preview",
      messages,
    });
    const parsed = parseSession(raw);
    expect(parsed?.messages[1]?.proposals?.every((proposal) => proposal.state === "error")).toBe(true);
  });

  it("rejects malformed or foreign payloads and returns null for empty sessions", () => {
    expect(parseSession(null)).toBeNull();
    expect(parseSession("not json")).toBeNull();
    expect(parseSession(JSON.stringify({ version: 2, messages: [] }))).toBeNull();
    expect(serializeSession({ sessionId: "s", scope: "selection", applyMode: "diff_preview", messages: [] })).toBeNull();
  });

  it("drops oldest messages until the serialized session fits the storage cap", () => {
    const big = "document text ".repeat(80_000);
    const messages: ChatMessage[] = [
      { id: "u-old", role: "user", content: big, createdAt: 0 },
      { id: "a-old", role: "assistant", content: big, createdAt: 1, status: "done" },
      { id: "u-new", role: "user", content: "Keep me.", createdAt: 2 },
      { id: "a-new", role: "assistant", content: "Last reply.", createdAt: 3, status: "done" },
    ];
    const raw = serializeSession({
      sessionId: "session-big",
      scope: "selection",
      applyMode: "diff_preview",
      messages,
    });
    expect(raw).not.toBeNull();
    expect((raw ?? "").length).toBeLessThanOrEqual(MAX_SERIALIZED_SESSION_CHARS);
    const parsed = parseSession(raw);
    expect(parsed?.messages.some((message) => message.id === "u-new")).toBe(true);
    expect(parsed?.messages.some((message) => message.id === "u-old")).toBe(false);
  });
});
