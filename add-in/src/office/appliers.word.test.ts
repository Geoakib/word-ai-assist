import { afterEach, describe, expect, it, vi } from "vitest";

import type { ContextSnapshot, EditProposal } from "../types";
import { applyProposal, DocumentEditError } from "./appliers";

interface TextTarget {
  getText(): string;
  setText(value: string): void;
}

interface GuardObject {
  isNullObject: boolean;
  load: (props?: string) => void;
}

interface FakeRangeOptions {
  parentTable?: GuardObject;
  parentCell?: GuardObject;
}

class FakeFont {
  bold: boolean | undefined;
  italic: boolean | undefined;
  underline: string | undefined;
  strikeThrough: boolean | undefined;
  size: number | undefined;
  name: string | undefined;
  color: string | undefined;
}

let recordedInsertedRanges: FakeRange[] = [];

class FakeRange {
  readonly font = new FakeFont();
  styleBuiltIn: string | undefined;
  private readonly guardOptions: FakeRangeOptions;

  constructor(
    private readonly target: TextTarget,
    public start: number,
    public end: number,
    guardOptions: FakeRangeOptions = {},
  ) {
    this.guardOptions = guardOptions;
  }

  get text(): string {
    return this.target.getText().slice(this.start, this.end);
  }

  load(_properties?: string): void {
    return undefined;
  }

  getRange(location: string): FakeRange {
    if (location === "Start") {
      return new FakeRange(this.target, this.start, this.start, this.guardOptions);
    }
    if (location === "End") {
      return new FakeRange(this.target, this.end, this.end, this.guardOptions);
    }
    return new FakeRange(this.target, this.start, this.end, this.guardOptions);
  }

  insertText(text: string, location: string): FakeRange {
    if (location !== "Replace") {
      throw new Error(`Unexpected insert location ${location}`);
    }
    const current = this.target.getText();
    const next = current.slice(0, this.start) + text + current.slice(this.end);
    this.target.setText(next);
    const inserted = new FakeRange(this.target, this.start, this.start + text.length, this.guardOptions);
    recordedInsertedRanges.push(inserted);
    return inserted;
  }

  insertComment(_text: string): void {
    return undefined;
  }

  get parentTableOrNullObject(): GuardObject {
    return (
      this.guardOptions.parentTable ?? {
        isNullObject: true,
        load: () => undefined,
      }
    );
  }

  get parentTableCellOrNullObject(): GuardObject {
    return (
      this.guardOptions.parentCell ?? {
        isNullObject: true,
        load: () => undefined,
      }
    );
  }
}

class FakeParagraph implements TextTarget {
  styleBuiltIn: string;
  private readonly rangeOptions: FakeRangeOptions;
  private body: FakeParagraph[] | null = null;

  constructor(
    private textValue: string,
    private readonly paragraphFactory: (paragraph: FakeParagraph, text: string, location: string) => FakeParagraph,
    styleBuiltIn = "Normal",
    rangeOptions: FakeRangeOptions = {},
  ) {
    this.styleBuiltIn = styleBuiltIn;
    this.rangeOptions = rangeOptions;
  }

  setBody(body: FakeParagraph[]): void {
    this.body = body;
  }

  get text(): string {
    return this.textValue;
  }

  getText(): string {
    return this.textValue;
  }

  setText(value: string): void {
    this.textValue = value;
  }

  load(_properties?: string): void {
    return undefined;
  }

  getRange(_location?: string): FakeRange {
    return new FakeRange(this, 0, this.textValue.length, this.rangeOptions);
  }

  insertParagraph(text: string, location: string): FakeParagraph {
    const inserted = this.paragraphFactory(this, text, location);
    if (this.body) {
      const index = this.body.indexOf(this);
      if (index >= 0) {
        const insertAt = location === "Before" ? index : index + 1;
        this.body.splice(insertAt, 0, inserted);
      }
    }
    return inserted;
  }
}

interface FakeWordState {
  paragraphs: FakeParagraph[];
  story: { text: string };
  selection: FakeRange;
  document: {
    load: ReturnType<typeof vi.fn>;
    changeTrackingMode: string;
    changeTrackingModeHistory: string[];
    getSelection: () => FakeRange;
    body: {
      paragraphs: { load: ReturnType<typeof vi.fn>; items: FakeParagraph[] };
      search: ReturnType<typeof vi.fn>;
      getRange: ReturnType<typeof vi.fn>;
    };
  };
  insertParagraphCalls: Array<{ anchor: string; text: string; location: string }>;
  insertedRanges: FakeRange[];
}

function installFakeWord(options: {
  selectionText: string;
  paragraphs?: Array<{ text: string; styleBuiltIn?: string }>;
  selectionGuard?: FakeRangeOptions;
}): FakeWordState {
  const insertedRanges: FakeRange[] = [];
  recordedInsertedRanges = insertedRanges;
  const story = { text: options.selectionText };
  const storyTarget: TextTarget = {
    getText: () => story.text,
    setText: (value) => {
      story.text = value;
    },
  };
  const insertParagraphCalls: FakeWordState["insertParagraphCalls"] = [];
  const paragraphList: FakeParagraph[] = [];
  const makeParagraph = (
    text: string,
    styleBuiltIn: string,
    rangeOptions: FakeRangeOptions = {},
  ): FakeParagraph =>
    new FakeParagraph(
      text,
      (anchor: FakeParagraph, insertedText: string, location: string): FakeParagraph => {
        insertParagraphCalls.push({ anchor: anchor.text, text: insertedText, location });
        const created: FakeParagraph = makeParagraph("", "Normal");
        return created;
      },
      styleBuiltIn,
      rangeOptions,
    );

  for (const paragraph of options.paragraphs ?? []) {
    paragraphList.push(makeParagraph(paragraph.text, paragraph.styleBuiltIn ?? "Normal"));
  }
  for (const paragraph of paragraphList) {
    paragraph.setBody(paragraphList);
  }

  const selection = new FakeRange(
    storyTarget,
    0,
    story.text.length,
    options.selectionGuard ?? {},
  );
  const changeTrackingModeHistory: string[] = [];
  let changeTrackingMode = "off";
  const body = {
    paragraphs: {
      load: vi.fn(),
      items: paragraphList,
    },
    search: vi.fn(() => {
      throw new Error("search is not expected in this test");
    }),
    getRange: vi.fn(),
  };
  const document = {
    load: vi.fn(),
    get changeTrackingMode(): string {
      return changeTrackingMode;
    },
    set changeTrackingMode(value: string) {
      changeTrackingMode = value;
      changeTrackingModeHistory.push(value);
    },
    changeTrackingModeHistory,
    getSelection: () => selection,
    body,
  };
  const context = {
    document,
    sync: vi.fn(async () => undefined),
  };
  const word = {
    InsertLocation: { replace: "Replace", before: "Before", after: "After" },
    RangeLocation: { content: "Content", start: "Start", end: "End" },
    ChangeTrackingMode: { trackAll: "trackAll", trackMineOnly: "trackMineOnly", off: "off" },
    run: async (callback: (requestContext: typeof context) => Promise<unknown>) => callback(context),
  };
  vi.stubGlobal("Word", word);
  vi.stubGlobal("Office", {
    context: { requirements: { isSetSupported: () => true } },
  });
  return {
    paragraphs: paragraphList,
    story,
    selection,
    document,
    insertParagraphCalls,
    insertedRanges,
  };
}

const baseSnapshot: ContextSnapshot = {
  scope: "selection",
  selectionText: "The old sentence.",
  actualSelectionText: "The old sentence.",
  cursorParagraphText: "The old sentence.",
  capturedAt: 0,
};

function selectionProposal(overrides: Partial<EditProposal> = {}): EditProposal {
  return {
    id: "word-test-1",
    target_scope: "selection",
    original_excerpt: "The old sentence.",
    proposed_text: "The new sentence.",
    rationale: "Clearer.",
    mode_hint: "track_changes",
    ...overrides,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Word.run applier contracts", () => {
  it("inserts paragraph-anchored captions as a real new paragraph without changing the anchor", async () => {
    const fake = installFakeWord({
      selectionText: "",
      paragraphs: [{ text: "Preceding heading.", styleBuiltIn: "Heading1" }],
    });
    const snapshot: ContextSnapshot = {
      scope: "full_document",
      selectionText: "",
      actualSelectionText: "",
      cursorParagraphText: "",
      capturedAt: 0,
    };
    const proposal = selectionProposal({
      target_scope: "insert_after",
      original_excerpt: "Preceding heading.",
      proposed_text: "Table 1. Household composition.",
      mode_hint: "diff_preview",
    });

    const result = await applyProposal(proposal, snapshot);

    expect(result).toMatchObject({ outcome: "applied", target: "insert", tracked: false });
    expect(fake.insertParagraphCalls).toEqual([
      { anchor: "Preceding heading.", text: "", location: "After" },
    ]);
    expect(fake.paragraphs).toHaveLength(2);
    expect(fake.paragraphs[0]?.text).toBe("Preceding heading.");
    expect(fake.paragraphs[1]?.text).toBe("Table 1. Household composition.");
    expect(fake.paragraphs[1]?.styleBuiltIn).toBe("Normal");
  });

  it("applies inline bold and italic Markdown as distinct formatted runs", async () => {
    const fake = installFakeWord({ selectionText: "The old sentence." });
    const proposal = selectionProposal({
      proposed_text: "The **fast** and *quick* system.",
      mode_hint: "diff_preview",
    });

    const result = await applyProposal(proposal, baseSnapshot);

    expect(result).toMatchObject({ outcome: "applied", target: "selection", tracked: false });
    expect(fake.story.text).toBe("The fast and quick system.");
    const fast = fake.insertedRanges.find((range) => range.text === "fast");
    const quick = fake.insertedRanges.find((range) => range.text === "quick");
    expect(fast?.font.bold).toBe(true);
    expect(quick?.font.italic).toBe(true);
  });

  it("refuses a multi-cell table selection before mutating the document", async () => {
    const fake = installFakeWord({
      selectionText: "The old sentence.",
      selectionGuard: {
        parentTable: { isNullObject: false, load: () => undefined },
        parentCell: { isNullObject: true, load: () => undefined },
      },
    });

    await expect(applyProposal(selectionProposal(), baseSnapshot)).rejects.toMatchObject({
      name: DocumentEditError.name,
      code: "TABLE_SELECTION",
    });
    expect(fake.story.text).toBe("The old sentence.");
  });

  it("fails closed when table-parent inspection errors", async () => {
    const fake = installFakeWord({
      selectionText: "The old sentence.",
      selectionGuard: {
        parentTable: {
          isNullObject: false,
          load: () => {
            throw new Error("Word API inspection failed");
          },
        },
        parentCell: { isNullObject: true, load: () => undefined },
      },
    });

    await expect(applyProposal(selectionProposal(), baseSnapshot)).rejects.toMatchObject({
      name: DocumentEditError.name,
      code: "WORD_ERROR",
    });
    expect(fake.story.text).toBe("The old sentence.");
  });

  it("enables Track Changes for the edit and restores the prior mode", async () => {
    const fake = installFakeWord({ selectionText: "The old sentence." });
    fake.document.changeTrackingMode = "off";

    const result = await applyProposal(selectionProposal(), baseSnapshot, { trackChanges: true });

    expect(result).toMatchObject({ outcome: "applied", target: "selection", tracked: true });
    expect(fake.document.changeTrackingModeHistory).toEqual(["off", "trackAll", "off"]);
    expect(fake.document.changeTrackingMode).toBe("off");
    expect(fake.story.text).toBe("The new sentence.");
  });
});
