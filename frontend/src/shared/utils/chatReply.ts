export type ReplyBlock =
  | { kind: "list"; items: string[] }
  | { kind: "text"; content: string };

export interface BoldSegment {
  bold: boolean;
  text: string;
}

export function parseReplyBlocks(text: string): ReplyBlock[] {
  const lines = text.split("\n");
  const blocks: ReplyBlock[] = [];
  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) continue;
    if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
      const item = trimmed.slice(2);
      const last = blocks[blocks.length - 1];
      if (last && last.kind === "list") {
        last.items.push(item);
      } else {
        blocks.push({ kind: "list", items: [item] });
      }
    } else {
      blocks.push({ kind: "text", content: trimmed });
    }
  }
  return blocks;
}

export function parseInlineBold(text: string): BoldSegment[] {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part) =>
    part.startsWith("**") && part.endsWith("**")
      ? { bold: true, text: part.slice(2, -2) }
      : { bold: false, text: part },
  );
}
