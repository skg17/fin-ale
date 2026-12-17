// What is kept in the browser, and what happens when the browser won't keep it.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test, { beforeEach } from "node:test";
import { keep, remove, removeAll, savedRecaps } from "../../web/saved.js";

const example = JSON.parse(readFileSync(new URL("../../web/example.json", import.meta.url)));
const recap = (year, id = "sam", extra = {}) => ({ ...example, year, person: { id, name: id }, ...extra });
const years = () => savedRecaps().map((s) => [s.recap.year, s.recap.person.id]);

let stored;
beforeEach(() => {
  stored = new Map();
  // Node has a localStorage of its own, which only warns.
  Object.defineProperty(globalThis, "localStorage", { configurable: true, writable: true, value: {
    getItem: (key) => stored.get(key) ?? null, setItem: (key, text) => stored.set(key, text),
    removeItem: (key) => stored.delete(key) } });
});

test("saving keeps the recap and its date, newest first, once per person and year", () => {
  assert.deepEqual(savedRecaps(), []);
  for (const one of [recap(2025), recap(2026), recap(2025, "ann"), recap(2025, "sam", { plays: 7 })]) assert.ok(keep(one));
  assert.deepEqual(years(), [[2025, "sam"], [2025, "ann"], [2026, "sam"]]);
  assert.equal(savedRecaps()[0].recap.plays, 7);
  assert.deepEqual([...stored.keys()], ["fin-ale.recaps"]);
  for (const entry of savedRecaps()) assert.deepEqual(Object.keys(entry), ["made", "recap"]);
});

test("deleting one, then all", () => {
  for (const one of [recap(2025), recap(2026)]) keep(one);
  remove(savedRecaps()[0]);
  assert.deepEqual(years(), [[2025, "sam"]]);
  removeAll();
  assert.equal(stored.size, 0);
});

test("damaged or newer data is ignored", () => {
  for (const text of ["not json", "null", "{}", "[null, 3, {}]", JSON.stringify([{ recap: recap(2025, "sam", { schema_version: 2 }) }])]) {
    stored.set("fin-ale.recaps", text);
    assert.deepEqual(savedRecaps(), [], text);
  }
});

test("a browser that refuses is reported, not a crash", () => {
  const refuse = () => { throw new Error("private window"); };
  globalThis.localStorage = { getItem: refuse, setItem: refuse, removeItem: refuse };
  assert.deepEqual(savedRecaps(), []);
  assert.equal(keep(recap(2025)), false);
  removeAll();
});
