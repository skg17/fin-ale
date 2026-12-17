import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { makeCards } from "../../web/cards.js";
import * as words from "../../web/words.js";
import { crc32, zip } from "../../web/zip.js";

const example = () => JSON.parse(readFileSync(new URL("../../web/example.json", import.meta.url)));
const ids = (recap) => makeCards(recap).map((card) => card.id);

test("zip files open elsewhere", async () => {
  assert.equal(crc32(new TextEncoder().encode("123456789")), 0xcbf43926);
  const files = ["a.png", "b.png"].map((name, i) => ({ name, bytes: new Uint8Array(1000 + i).fill(i + 7) }));
  const path = join(mkdtempSync(join(tmpdir(), "fin-ale-")), "test.zip");
  writeFileSync(path, new Uint8Array(await zip(files).arrayBuffer()));
  const check = "import sys,zipfile; z=zipfile.ZipFile(sys.argv[1]); assert z.testzip() is None; print([(i.filename,i.file_size) for i in z.infolist()])";
  assert.equal(execFileSync("python3", ["-c", check, path]).toString().trim(), "[('a.png', 1000), ('b.png', 1001)]");
});

test("how numbers and dates read", () => {
  assert.deepEqual([words.hourRange(0), words.hourRange(11), words.hourRange(20), words.hourRange(23)],
    ["12 to 1 AM", "11 AM to 12 PM", "8 to 9 PM", "11 PM to 12 AM"]);
  assert.deepEqual([words.long(3600), words.long(5400), words.long(90), words.long(770400)],
    ["1 hour", "1.5 hours", "2 minutes", "214 hours"]);
  assert.deepEqual([words.weekday(1), words.weekday(7), words.month(11)], ["Monday", "Sunday", "November"]);
  assert.deepEqual([words.percent(0.004), words.percent(0), words.percent(0.346)], ["under 1%", "0%", "35%"]);
});

test("dates don't depend on the computer's time zone", () => {
  const before = process.env.TZ;
  try {
    for (const zone of ["Pacific/Kiritimati", "Pacific/Pago_Pago", "UTC"]) {
      process.env.TZ = zone;
      assert.equal(words.dayMonthYear("2026-01-01"), "January 1, 2026");
      assert.equal(words.weekdayDayMonth("2026-11-14"), "Saturday, November 14");
      assert.equal(words.month(1), "January");
    }
  } finally {
    if (before === undefined) delete process.env.TZ; else process.env.TZ = before;
  }
});

test("singular, plural and missing", () => {
  assert.deepEqual([words.count(1, "play"), words.count(1234, "play"), words.count(2, "person", "people")],
    ["1 play", "1,234 plays", "2 people"]);
  assert.deepEqual([words.long(60), words.short(null), words.short(0), words.short(36000)], ["1 minute", "", "0 min", "10 h"]);
  assert.equal(words.list(["a", "b", "c"]), "a, b, and c");
});

test("cards without data are left out", () => {
  const recap = example();
  assert.equal(ids(recap).length, 11);
  recap.flags.top_episodes.missing = "no_repeats";
  recap.household.people = 1;
  const left = ids(recap);
  assert.ok(!left.includes("episodes") && !left.includes("household"));
});

test("a quiet year still has its totals", () => {
  const recap = example();
  for (const field of Object.keys(recap.flags)) if (field !== "plays") recap.flags[field].missing = "too_few_plays";
  Object.assign(recap, { plays: 2, plays_with_time: 0, watch_seconds: null, top_shows: [], top_movies: [],
    top_episodes: [], top_genres: [], busiest_hour: null });
  assert.deepEqual(ids(recap), ["intro", "total", "summary"]);
  assert.match(makeCards(recap)[1].text.join(" "), /2 plays in 2025.*quiet year/);
});

test("a name is only used when asked for", () => {
  const said = (showName) => JSON.stringify(makeCards(example(), { showName }).map((card) => card.text));
  assert.match(said(true), /Sam/);
  assert.doesNotMatch(said(false), /Sam/);
});
