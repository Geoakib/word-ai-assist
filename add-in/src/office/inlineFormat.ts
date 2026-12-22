export interface InlineSegment {
  text: string;
  bold: boolean;
  italic: boolean;
}

/**
 * Parse lightweight inline Markdown supported by Word AI Assist:
 * `**bold**`, `*italic*`, and `***bold italic***` (including nesting).
 *
 * Only single-line paired markers with non-whitespace edges are recognized;
 * unmatched markers and escaped `\*` stay literal. No other Markdown syntax
 * (headings, lists, links, underscores, code) is interpreted.
 */
export function parseInlineMarkdown(input: string): InlineSegment[] {
  const segments: InlineSegment[] = [];

  const addSegment = (text: string, bold: boolean, italic: boolean): void => {
    if (!text) {
      return;
    }
    const last = segments[segments.length - 1];
    if (last && last.bold === bold && last.italic === italic) {
      last.text += text;
    } else {
      segments.push({ text, bold, italic });
    }
  };

  const scan = (text: string, bold: boolean, italic: boolean): void => {
    let buffer = "";
    let index = 0;

    const flush = (): void => {
      if (buffer) {
        addSegment(buffer, bold, italic);
        buffer = "";
      }
    };

    while (index < text.length) {
      const char = text[index];
      if (char === "\\" && text[index + 1] === "*") {
        buffer += "*";
        index += 2;
        continue;
      }
      if (char !== "*") {
        buffer += char;
        index += 1;
        continue;
      }

      let count = 0;
      while (text[index + count] === "*") {
        count += 1;
      }
      if (count > 3) {
        buffer += text.slice(index, index + count);
        index += count;
        continue;
      }

      const contentStart = index + count;
      const firstContent = text[contentStart];
      if (!firstContent || /\s/.test(firstContent)) {
        buffer += char;
        index += 1;
        continue;
      }

      let closeIndex = -1;
      let scanIndex = contentStart;
      while (scanIndex < text.length) {
        const scanChar = text[scanIndex];
        if (scanChar === "\n" || scanChar === "\r") {
          break;
        }
        if (scanChar === "\\" && text[scanIndex + 1] === "*") {
          scanIndex += 2;
          continue;
        }
        if (scanChar === "*") {
          let closeCount = 0;
          while (text[scanIndex + closeCount] === "*") {
            closeCount += 1;
          }
          if (closeCount === count && scanIndex > contentStart && !/\s/.test(text[scanIndex - 1] ?? "")) {
            closeIndex = scanIndex;
            break;
          }
          scanIndex += closeCount;
          continue;
        }
        scanIndex += 1;
      }

      if (closeIndex === -1) {
        buffer += char;
        index += 1;
        continue;
      }

      flush();
      const inner = text.slice(contentStart, closeIndex);
      const innerBold = bold || count === 2 || count === 3;
      const innerItalic = italic || count === 1 || count === 3;
      scan(inner, innerBold, innerItalic);
      index = closeIndex + count;
    }

    flush();
  };

  scan(input, false, false);
  return segments;
}

export function stripInlineMarkdown(input: string): string {
  return parseInlineMarkdown(input)
    .map((segment) => segment.text)
    .join("");
}

export function hasInlineMarkdown(input: string): boolean {
  return parseInlineMarkdown(input).some((segment) => segment.bold || segment.italic);
}

export function describeInlineFormatting(input: string): string[] {
  const labels = new Set<string>();
  for (const segment of parseInlineMarkdown(input)) {
    if (segment.bold && segment.italic) {
      labels.add("Inline bold + italic");
    } else if (segment.bold) {
      labels.add("Inline bold");
    } else if (segment.italic) {
      labels.add("Inline italic");
    }
  }
  return [...labels];
}
