import assert from "node:assert/strict";
import { test } from "node:test";

import { parseInline, parseMarkdown, safeHref } from "../src/lib/markdown.ts";

test("only http and https links are kept", () => {
  assert.equal(safeHref("https://example.com/a"), "https://example.com/a");
  assert.equal(safeHref("javascript:alert(1)"), null);
  assert.equal(safeHref("data:text/html,x"), null);
  assert.equal(safeHref(" //evil.com "), null);
});

test("a javascript link becomes plain text", () => {
  assert.deepEqual(parseInline("[click](javascript:alert(1))"), [{ t: "text", v: "click" }]);
});

test("html in text stays text", () => {
  assert.deepEqual(parseInline("<img src=x onerror=alert(1)>"), [{ t: "text", v: "<img src=x onerror=alert(1)>" }]);
});

test("inline styles parse", () => {
  const nodes = parseInline("use `print()` and **bold** and *soft*");
  assert.deepEqual(nodes.map((n) => n.t), ["text", "code", "text", "strong", "text", "em"]);
});

test("fenced code keeps its content untouched, including markdown", () => {
  const blocks = parseMarkdown("```python\nx = '**no**'\n# not a heading\n```");
  assert.deepEqual(blocks, [{ t: "code", lang: "python", v: "x = '**no**'\n# not a heading" }]);
});

test("an unclosed fence does not swallow the page forever or crash", () => {
  const blocks = parseMarkdown("```js\nlet a = 1;");
  assert.equal(blocks.length, 1);
  assert.equal(blocks[0]?.t, "code");
});

test("headings never become h1", () => {
  const b = parseMarkdown("# Title\n### Deep");
  assert.deepEqual(b.map((x) => (x.t === "heading" ? x.level : 0)), [2, 3]);
});

test("lists, quotes and paragraphs", () => {
  const b = parseMarkdown("Intro line\ncontinues\n\n- a\n- b\n\n1. one\n2. two\n\n> note");
  assert.deepEqual(b.map((x) => x.t), ["p", "list", "list", "quote"]);
  const first = b[1];
  assert.ok(first && first.t === "list" && !first.ordered && first.items.length === 2);
  const second = b[2];
  assert.ok(second && second.t === "list" && second.ordered);
});

test("empty input gives no blocks", () => {
  assert.deepEqual(parseMarkdown("  \n\n"), []);
});
