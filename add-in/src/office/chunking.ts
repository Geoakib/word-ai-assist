import type { DocumentChunk, OutlineEntry } from "../types";
import { cleanParagraphText } from "./text";

export const CHUNK_TARGET_CHARS = 1_400;
export const CHUNK_MAX_CHARS = 2_200;
export const MAX_OUTLINE_ENTRIES = 300;

export function detectHeadingLevel(style: string | undefined, styleBuiltIn?: string | undefined): number | null {
  for (const candidate of [styleBuiltIn, style]) {
    const normalized = (candidate ?? "").trim().toLowerCase();
    if (!normalized) {
      continue;
    }
    if (normalized === "title") {
      return 0;
    }
    const match = /^heading\s*([1-9])$/.exec(normalized) ?? /^h([1-9])$/.exec(normalized);
    if (match) {
      return Number(match[1]);
    }
  }
  return null;
}

export function buildOutline(
  paragraphs: string[],
  styles: string[],
  builtInStyles?: string[],
): OutlineEntry[] {
  const outline: OutlineEntry[] = [];
  for (let index = 0; index < paragraphs.length; index += 1) {
    const text = (paragraphs[index] ?? "").trim();
    if (!text) {
      continue;
    }
    const level = detectHeadingLevel(styles[index], builtInStyles?.[index]);
    if (level === null) {
      continue;
    }
    outline.push({
      index: index + 1,
      level,
      text: text.slice(0, 500),
    });
    if (outline.length >= MAX_OUTLINE_ENTRIES) {
      break;
    }
  }
  return outline;
}

export function splitLongText(text: string, maxChars: number): string[] {
  if (text.length <= maxChars) {
    return [text];
  }

  const sentences = text.split(/(?<=[.!?。！？])\s+|\n+/).filter((part) => part.trim().length > 0);
  const pieces: string[] = [];
  let current = "";

  const pushCurrent = () => {
    if (current.trim()) {
      pieces.push(current.trim());
    }
    current = "";
  };

  const pushHardSplit = (block: string) => {
    let rest = block.trim();
    while (rest.length > maxChars) {
      let cut = rest.lastIndexOf(" ", maxChars);
      if (cut < Math.floor(maxChars * 0.5)) {
        cut = maxChars;
      }
      pieces.push(rest.slice(0, cut).trim());
      rest = rest.slice(cut).trim();
    }
    if (rest) {
      pieces.push(rest);
    }
  };

  for (const sentence of sentences) {
    if (sentence.length > maxChars) {
      pushCurrent();
      pushHardSplit(sentence);
      continue;
    }
    const candidate = current ? `${current} ${sentence}` : sentence;
    if (candidate.length > maxChars) {
      pushCurrent();
      current = sentence;
    } else {
      current = candidate;
    }
  }
  pushCurrent();
  return pieces.length > 0 ? pieces : [text.slice(0, maxChars)];
}

export function buildChunks(
  paragraphs: string[],
  targetChars = CHUNK_TARGET_CHARS,
  maxChars = CHUNK_MAX_CHARS,
): DocumentChunk[] {
  const chunks: DocumentChunk[] = [];
  let current: string[] = [];
  let currentStart = -1;
  let currentEnd = -1;
  let currentChars = 0;

  const addChunk = (text: string, startIndex: number, endIndex: number) => {
    chunks.push({
      id: `chunk-${chunks.length + 1}`,
      text,
      paragraph_start: startIndex + 1,
      paragraph_end: endIndex + 1,
      char_count: text.length,
    });
  };

  const flush = () => {
    if (current.length === 0) {
      return;
    }
    addChunk(current.join("\n\n"), currentStart, currentEnd);
    current = [];
    currentStart = -1;
    currentEnd = -1;
    currentChars = 0;
  };

  for (let index = 0; index < paragraphs.length; index += 1) {
    const text = cleanParagraphText(paragraphs[index] ?? "").trim();
    if (!text) {
      continue;
    }

    if (text.length > maxChars) {
      flush();
      for (const piece of splitLongText(text, maxChars)) {
        addChunk(piece, index, index);
      }
      continue;
    }

    const addition = current.length === 0 ? text.length : text.length + 2;
    if (current.length > 0 && currentChars + addition > targetChars) {
      flush();
    }
    if (current.length === 0) {
      currentStart = index;
    }
    current.push(text);
    currentEnd = index;
    currentChars += current.length === 1 ? text.length : text.length + 2;
  }
  flush();

  return chunks;
}
