import type { ReactNode } from "react";

import { parseMarkdown, type Block, type Inline } from "../lib/markdown.ts";

function inline(nodes: Inline[]): ReactNode {
  return nodes.map((n, i) => {
    switch (n.t) {
      case "text":
        return n.v;
      case "code":
        return <code key={i}>{n.v}</code>;
      case "strong":
        return <strong key={i}>{inline(n.c)}</strong>;
      case "em":
        return <em key={i}>{inline(n.c)}</em>;
      case "link":
        return (
          <a key={i} href={n.href} target="_blank" rel="noopener noreferrer">
            {inline(n.c)}
          </a>
        );
    }
  });
}

function block(b: Block, i: number): ReactNode {
  switch (b.t) {
    case "heading": {
      const Tag = `h${b.level}` as "h2" | "h3" | "h4";
      return <Tag key={i}>{inline(b.c)}</Tag>;
    }
    case "p":
      return <p key={i}>{inline(b.c)}</p>;
    case "quote":
      return <blockquote key={i}>{inline(b.c)}</blockquote>;
    case "list": {
      const Tag = b.ordered ? "ol" : "ul";
      return (
        <Tag key={i}>
          {b.items.map((item, k) => (
            <li key={k}>{inline(item)}</li>
          ))}
        </Tag>
      );
    }
    case "code":
      return <CodeBlock key={i} lang={b.lang} code={b.v} />;
  }
}

export function CodeBlock({ lang, code }: { lang: string; code: string }) {
  return (
    <figure className="codeblock">
      {lang && <figcaption>{lang}</figcaption>}
      <pre tabIndex={0}>
        <code>{code}</code>
      </pre>
    </figure>
  );
}

/** Renders lesson Markdown as React elements. Nothing is inserted as raw HTML. */
export function Markdown({ source }: { source: string }) {
  return <div className="prose">{parseMarkdown(source).map(block)}</div>;
}
