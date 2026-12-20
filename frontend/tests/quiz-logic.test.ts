import assert from "node:assert/strict";
import { test } from "node:test";

import { attemptsLabel, buildAnswers, clock, isAnswered, pick, secondsLeft, unansweredCount } from "../src/lib/quiz-logic.ts";
import type { QuizQuestion } from "../src/lib/types.ts";

const q = (id: string, type: QuizQuestion["type"]): QuizQuestion => ({ id, type, prompt: "?", points: 1, options: [{ id: "a", text: "A" }, { id: "b", text: "B" }] });

test("time left counts down and never goes below zero", () => {
  const deadline = new Date(10_000).toISOString();
  assert.equal(secondsLeft(deadline, 0), 10);
  assert.equal(secondsLeft(deadline, 9_500), 1);
  assert.equal(secondsLeft(deadline, 20_000), 0);
  assert.equal(secondsLeft(null, 0), null);
  assert.equal(secondsLeft("nonsense", 0), null);
});

test("clock formatting", () => {
  assert.equal(clock(0), "0:00");
  assert.equal(clock(65), "1:05");
  assert.equal(clock(600), "10:00");
  assert.equal(clock(-5), "0:00");
});

test("single choice replaces, multiple choice toggles", () => {
  const single = q("s", "single");
  let d = pick({}, single, "a");
  d = pick(d, single, "b");
  assert.deepEqual(d.s, ["b"]);
  const multi = q("m", "multiple");
  d = pick(d, multi, "a");
  d = pick(d, multi, "b");
  d = pick(d, multi, "a");
  assert.deepEqual(d.m, ["b"]);
});

test("blank and whitespace answers count as unanswered and are not sent", () => {
  const qs = [q("s", "single"), q("f", "fill_blank"), q("m", "multiple")];
  const draft = { f: "   ", m: [] as string[] };
  assert.equal(unansweredCount(qs, draft), 3);
  assert.deepEqual(buildAnswers(qs, draft), {});
});

test("answers are trimmed and keyed by question id", () => {
  const qs = [q("s", "single"), q("f", "fill_blank")];
  const draft = { s: ["a"], f: "  42 " };
  assert.ok(isAnswered(qs[1]!, draft));
  assert.deepEqual(buildAnswers(qs, draft), { s: ["a"], f: "42" });
});

test("attempt labels", () => {
  assert.equal(attemptsLabel(null), "Unlimited attempts");
  assert.equal(attemptsLabel(1), "1 attempt left");
  assert.equal(attemptsLabel(0), "0 attempts left");
});
