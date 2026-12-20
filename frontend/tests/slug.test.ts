import assert from "node:assert/strict";
import { test } from "node:test";

import { slugify, validSlug } from "../src/lib/slug.ts";

test("slugify makes safe slugs", () => {
  assert.equal(slugify("Python Basics"), "python-basics");
  assert.equal(slugify("  C++ First Steps! "), "cpp-first-steps");
  assert.equal(slugify("Café déjà vu"), "cafe-deja-vu");
  assert.equal(slugify("---"), "");
  assert.equal(slugify("a".repeat(300)).length, 120);
});

test("validSlug", () => {
  assert.ok(validSlug("python-basics"));
  assert.ok(!validSlug("Python"));
  assert.ok(!validSlug("a"));
  assert.ok(!validSlug("a--b"));
  assert.ok(!validSlug("-a"));
});
