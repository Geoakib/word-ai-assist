export interface SSEParser {
  push(chunk: string): void;
  flush(): void;
}

/**
 * Incremental Server-Sent Events parser. Handles CRLF, chunk boundaries, comments,
 * multi-line data fields, and a final event without a trailing blank line.
 */
export function createSSEParser(onMessage: (event: string, data: string) => void): SSEParser {
  let buffer = "";

  const processBlock = (raw: string): void => {
    let event = "message";
    const dataLines: string[] = [];

    for (const line of raw.split("\n")) {
      if (!line || line.startsWith(":")) {
        continue;
      }
      const colon = line.indexOf(":");
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? "" : line.slice(colon + 1);
      if (value.startsWith(" ")) {
        value = value.slice(1);
      }
      if (field === "event") {
        event = value;
      } else if (field === "data") {
        dataLines.push(value);
      }
    }

    if (dataLines.length > 0) {
      onMessage(event, dataLines.join("\n"));
    }
  };

  return {
    push(chunk: string): void {
      if (!chunk) {
        return;
      }
      buffer += chunk;
      buffer = buffer.replace(/\r\n/g, "\n");
      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const block = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        processBlock(block);
        boundary = buffer.indexOf("\n\n");
      }
    },
    flush(): void {
      buffer = `${buffer}\n`.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
      const remaining = buffer.trim();
      buffer = "";
      if (remaining) {
        processBlock(remaining);
      }
    },
  };
}
