/**
 * Normalize Word text (which uses CR/CRLF paragraph marks and non-breaking spaces)
 * into the representation exchanged with the proxy and model.
 */
export function canonicalText(text: string): string {
  return text
    .replace(/\r\n/g, "\n")
    .replace(/[\r\u2028\u2029]/g, "\n")
    .replace(/\u00a0/g, " ")
    .replace(/\n+$/g, "");
}

export function cleanParagraphText(text: string): string {
  return canonicalText(text).replace(/\n+$/g, "");
}

/**
 * Key used to compare a proposed excerpt with live document text. It tolerates
 * whitespace-only differences from Word but does not alter words or punctuation.
 */
export function matchKey(text: string): string {
  return canonicalText(text)
    .replace(/[ \t]+/g, " ")
    .replace(/ *\n */g, "\n")
    .replace(/\n{2,}/g, "\n")
    .trim();
}

export function looseKey(text: string): string {
  return text.replace(/\s+/g, " ").trim().toLowerCase();
}

export function excerptMatches(targetText: string, excerpt: string): boolean {
  const targetKey = matchKey(targetText);
  const excerptKey = matchKey(excerpt);
  if (!targetKey || !excerptKey) {
    return false;
  }
  if (targetKey === excerptKey) {
    return true;
  }
  const normalizedTarget = canonicalText(targetText).trim();
  const normalizedExcerpt = canonicalText(excerpt).trim();
  return normalizedTarget.length > 0 && normalizedTarget === normalizedExcerpt;
}

export function truncateText(text: string, maxChars: number, ellipsis = "…"): string {
  if (text.length <= maxChars) {
    return text;
  }
  if (maxChars <= ellipsis.length) {
    return text.slice(0, Math.max(0, maxChars));
  }
  return `${text.slice(0, maxChars - ellipsis.length).trimEnd()}${ellipsis}`;
}

export function isAbortError(error: unknown): boolean {
  return (
    (error instanceof DOMException && error.name === "AbortError") ||
    (error instanceof Error && error.name === "AbortError")
  );
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) {
    return error.message;
  }
  if (typeof error === "string" && error) {
    return error;
  }
  return "Something went wrong.";
}
