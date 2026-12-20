// A small, safe Markdown parser. It produces plain data, never HTML, so lesson text cannot inject markup.
// Supported: headings, paragraphs, bullet and numbered lists, fenced code, quotes, bold, italic, inline code, links.

export type Inline =
  | { t: "text"; v: string }
  | { t: "code"; v: string }
  | { t: "strong"; c: Inline[] }
  | { t: "em"; c: Inline[] }
  | { t: "link"; href: string; c: Inline[] };

export type Block =
  | { t: "heading"; level: 2 | 3 | 4; c: Inline[] }
  | { t: "p"; c: Inline[] }
  | { t: "list"; ordered: boolean; items: Inline[][] }
  | { t: "code"; lang: string; v: string }
  | { t: "quote"; c: Inline[] };

/** Only web links are allowed. javascript:, data: and the like become plain text. */
export function safeHref(raw: string): string | null {
  const href = raw.trim();
  return /^https?:\/\/[^\s]+$/i.test(href) ? href : null;
}

export function parseInline(src: string): Inline[] {
  const out: Inline[] = [];
  let text = "";
  const flush = () => {
    if (text) out.push({ t: "text", v: text });
    text = "";
  };
  let i = 0;
  while (i < src.length) {
    const rest = src.slice(i);
    let m: RegExpExecArray | null;
    if ((m = /^`([^`\n]+)`/.exec(rest))) {
      flush();
      out.push({ t: "code", v: m[1] ?? "" });
      i += m[0].length;
    } else if ((m = /^\*\*([^*\n]+)\*\*/.exec(rest))) {
      flush();
      out.push({ t: "strong", c: parseInline(m[1] ?? "") });
      i += m[0].length;
    } else if ((m = /^\*([^*\n]+)\*/.exec(rest))) {
      flush();
      out.push({ t: "em", c: parseInline(m[1] ?? "") });
      i += m[0].length;
    } else if ((m = /^\[([^\]\n]+)\]\(((?:[^()\s]|\([^()\s]*\))+)\)/.exec(rest))) {
      const href = safeHref(m[2] ?? "");
      if (href) {
        flush();
        out.push({ t: "link", href, c: parseInline(m[1] ?? "") });
      } else {
        text += m[1] ?? "";
      }
      i += m[0].length;
    } else {
      text += src[i];
      i += 1;
    }
  }
  flush();
  return out;
}

export function parseMarkdown(source: string): Block[] {
  const lines = source.replace(/\r\n?/g, "\n").split("\n");
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i] ?? "";
    if (!line.trim()) {
      i++;
      continue;
    }
    const fence = /^```\s*([A-Za-z0-9+#_-]*)\s*$/.exec(line);
    if (fence) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !/^```\s*$/.test(lines[i] ?? "")) body.push(lines[i++] ?? "");
      i++; // closing fence, or end of text
      blocks.push({ t: "code", lang: fence[1] ?? "", v: body.join("\n") });
      continue;
    }
    const heading = /^(#{1,4})\s+(.+?)\s*#*\s*$/.exec(line);
    if (heading) {
      // The page title is the lesson title, so "#" in the body is shown as a second-level heading.
      const level = Math.min(4, Math.max(2, (heading[1] ?? "##").length)) as 2 | 3 | 4;
      blocks.push({ t: "heading", level, c: parseInline(heading[2] ?? "") });
      i++;
      continue;
    }
    const bullet = /^\s*[-*]\s+(.*)$/;
    const numbered = /^\s*\d+[.)]\s+(.*)$/;
    if (bullet.test(line) || numbered.test(line)) {
      const ordered = numbered.test(line);
      const re = ordered ? numbered : bullet;
      const items: Inline[][] = [];
      while (i < lines.length && re.test(lines[i] ?? "")) {
        items.push(parseInline(re.exec(lines[i] ?? "")?.[1] ?? ""));
        i++;
      }
      blocks.push({ t: "list", ordered, items });
      continue;
    }
    if (/^>\s?/.test(line)) {
      const quoted: string[] = [];
      while (i < lines.length && /^>\s?/.test(lines[i] ?? "")) quoted.push((lines[i++] ?? "").replace(/^>\s?/, ""));
      blocks.push({ t: "quote", c: parseInline(quoted.join(" ")) });
      continue;
    }
    const para: string[] = [];
    while (i < lines.length && (lines[i] ?? "").trim() && !/^(```|#{1,4}\s|>\s?|\s*[-*]\s|\s*\d+[.)]\s)/.test(lines[i] ?? "")) {
      para.push((lines[i++] ?? "").trim());
    }
    if (para.length === 0) {
      para.push(line.trim());
      i++;
    }
    blocks.push({ t: "p", c: parseInline(para.join(" ")) });
  }
  return blocks;
}
