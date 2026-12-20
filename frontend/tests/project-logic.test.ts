import assert from "node:assert/strict";
import { test } from "node:test";

import { categoryLabel, cleanCode, submissionLabel, validateProjectUrl } from "../src/lib/project-logic.ts";

test("only public https links pass", () => {
  assert.equal(validateProjectUrl("https://github.com/me/app"), null);
  assert.ok(validateProjectUrl(""));
  assert.ok(validateProjectUrl("http://github.com/me/app"));
  assert.ok(validateProjectUrl("javascript:alert(1)"));
  assert.ok(validateProjectUrl("https://localhost/x"));
  assert.ok(validateProjectUrl("https://intranet/x"));
  assert.ok(validateProjectUrl("https://a.com/with space"));
  assert.ok(validateProjectUrl("not a url"));
});

test("labels and code cleanup", () => {
  assert.equal(submissionLabel("changes_requested"), "Changes requested");
  assert.equal(submissionLabel("other"), "other");
  assert.equal(categoryLabel("cpp"), "C++");
  assert.equal(cleanCode(" co-ab12 cd34 "), "CO-AB12CD34");
});
