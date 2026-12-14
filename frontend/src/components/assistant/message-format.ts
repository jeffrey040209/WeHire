/**
 * Tiny plain-text layout for assistant replies. Recognises paragraphs, short bold section labels,
 * "- " / "• " bullet lists (one nested level) and "1. " numbered lists. Nothing is parsed as HTML
 * or Markdown links; inline **bold** is rendered separately by EmphasizedText.
 */
export type ListItem = { text: string; depth: 0 | 1; marker: string };
export type Block =
  | { kind: "paragraph"; text: string }
  | { kind: "label"; text: string }
  | { kind: "list"; ordered: boolean; items: ListItem[] };

const BULLET = /^(\s*)[-*•]\s+(.+)$/;
const NUMBER = /^(\s*)(\d{1,2})[.)]\s+(.+)$/;

/** Rescue "Label: - item - item" written on one line into a label plus one line per item. */
function unfold(line: string): string[] {
  const match = line.match(/^(.{1,90}?:\**)\s+[-•]\s+(.+)$/);
  if (!match || BULLET.test(line)) return [line];
  const items = match[2].split(/\s+[-•]\s+(?=[\p{Lu}\p{N}*#])/u);
  return items.length < 2 ? [line] : [match[1], ...items.map(item => `- ${item}`)];
}

function isListLine(line: string | undefined) {
  return !!line && (BULLET.test(line) || NUMBER.test(line));
}

/** A whole-line bold label directly above a list, e.g. "**Strengths**" or "**Next steps:**". */
function labelText(line: string, next: string | undefined) {
  const bold = line.trim().match(/^\*\*([^*]{1,80}?):?\*\*:?$/);
  return bold && isListLine(next) ? bold[1] : null;
}

export function parseMessage(text: string): Block[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n").flatMap(unfold);
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) blocks.push({ kind: "paragraph", text: paragraph.join(" ") });
    paragraph = [];
  };
  lines.forEach((raw, index) => {
    const line = raw.trimEnd();
    if (!line.trim()) { flush(); return; }
    const bullet = line.match(BULLET);
    const number = bullet ? null : line.match(NUMBER);
    if (bullet || number) {
      flush();
      const ordered = !!number;
      const depth: 0 | 1 = (bullet ?? number)![1].replace(/\t/g, "  ").length >= 2 ? 1 : 0;
      const item = { text: bullet ? bullet[2] : number![3], depth, marker: number ? number[2] : "" };
      const last = blocks.at(-1);
      if (last?.kind === "list" && (depth === 1 || last.ordered === ordered)) last.items.push(item);
      else blocks.push({ kind: "list", ordered, items: [{ ...item, depth: 0 }] });
      return;
    }
    const label = labelText(line, lines.slice(index + 1).find(next => next.trim()));
    if (label) { flush(); blocks.push({ kind: "label", text: label }); return; }
    paragraph.push(line.trim());
  });
  flush();
  return blocks;
}
