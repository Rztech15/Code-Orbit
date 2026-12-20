import assert from "node:assert/strict";
import { test } from "node:test";

import { intervalLabel, normalizePkMobile, normalizeTransactionId, paymentStatusLabel, validateSenderNumber, validateTransactionId } from "../src/lib/billing-logic.ts";

test("transaction ids are cleaned and checked", () => {
  assert.equal(normalizeTransactionId(" ab-12 cd34 "), "AB12CD34");
  assert.equal(normalizeTransactionId("abc"), null);
  assert.equal(normalizeTransactionId("ab$12345"), null);
  assert.equal(normalizeTransactionId("A".repeat(31)), null);
  assert.ok(validateTransactionId(""));
  assert.equal(validateTransactionId("12345678901"), null);
});

test("pakistani mobile numbers accept common forms", () => {
  for (const ok of ["03001234567", "0300 1234567", "0300-1234567", "+92 300 1234567", "923001234567"]) {
    assert.equal(normalizePkMobile(ok), "03001234567", ok);
  }
  assert.equal(normalizePkMobile("0400 1234567"), null);
  assert.equal(normalizePkMobile("٠٣٠٠١٢٣٤٥٦٧"), null);
});

test("sender number is optional", () => {
  assert.equal(validateSenderNumber(""), null);
  assert.equal(validateSenderNumber("  "), null);
  assert.ok(validateSenderNumber("123"));
});

test("labels", () => {
  assert.equal(intervalLabel("month"), "per month");
  assert.equal(intervalLabel("year"), "per year");
  assert.equal(paymentStatusLabel("paid"), "Approved");
  assert.equal(paymentStatusLabel("weird"), "weird");
});

import { rupeesToMinor } from "../src/lib/billing-logic.ts";

test("prices are whole rupees turned into paisa", () => {
  assert.equal(rupeesToMinor("1500"), 150000);
  assert.equal(rupeesToMinor("1,500"), 150000);
  assert.equal(rupeesToMinor(" 12 000 "), 1200000);
  for (const bad of ["", "0", "15.5", "-5", "abc", "1000001", "٣٠٠"]) assert.equal(rupeesToMinor(bad), null, bad);
});
