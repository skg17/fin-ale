// Draws every card on a stand-in canvas. What they look like is checked by eye, not here.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { artIds, makeCards, paintCard, SIZES } from "../../web/cards.js";
import { Paint } from "../../web/paint.js";

const example = () => JSON.parse(readFileSync(new URL("../../web/example.json", import.meta.url)));

// Remembers the text, and refuses any number that isn't one. Letters are half as wide as they are tall.
function fakeCanvas() {
  const said = [], state = { font: "" };
  const context = new Proxy(state, {
    get(_, name) {
      if (name in state) return state[name];
      return (...args) => {
        for (const value of args.flat()) if (typeof value === "number") assert.ok(Number.isFinite(value), `${name}(${args})`);
        if (name === "fillText") said.push(args[0]);
        if (name === "measureText") return { width: [...args[0]].length * Number(state.font.match(/(\d+)px/)[1]) / 2 };
      };
    },
  });
  return { width: 0, height: 0, said, getContext: () => context };
}

function drawAll(recap, options) {
  const all = {};
  for (const card of makeCards(recap, options)) {
    for (const size of Object.keys(SIZES)) {
      for (const moment of [0, 0.3, 1]) {
        const canvas = fakeCanvas();
        paintCard(canvas, card, size, moment);
        assert.deepEqual([canvas.width, canvas.height], SIZES[size]);
        for (const text of [...canvas.said, ...card.text]) assert.doesNotMatch(String(text), /undefined|null|NaN|\[object/, card.id);
        if (moment === 1) all[`${card.id} ${size}`] = canvas.said;
      }
    }
  }
  return all;
}

test("every card draws at both sizes, from its first moment to its last", () => {
  const drawn = drawAll(example());
  assert.equal(Object.keys(drawn).length, 22);
  for (const [name, said] of Object.entries(drawn)) assert.ok(said.includes("Fin-ale"), name);
  assert.ok(drawn["shows story"].some((text) => text.startsWith("Harbour")));
});

test("with artwork", () => {
  const recap = example(), ids = artIds(recap);
  assert.ok(ids.length > 5);
  drawAll(recap, { art: new Map(ids.map((id) => [id, { width: 600, height: 900 }])) });
});

test("titles that are long, right to left, emoji or missing", () => {
  for (const title of ["An Extremely Long Title That Goes On And On ".repeat(8), "ليلة طويلة", "👩‍👩‍👧‍👦🏴‍☠️", "Donaudampfschifffahrt".repeat(9), ""]) {
    const recap = example();
    for (const row of [...recap.top_shows, ...recap.top_movies, ...recap.top_episodes]) row.title = title;
    recap.top_genres[0].name = recap.person.name = title;
    drawAll(recap);
  }
});

test("data that is partly missing", () => {
  const recap = example();
  recap.period.so_far = true;
  recap.household.person_share = null;
  recap.months.forEach((m, i) => { if (i < 4) Object.assign(m, { coverage: "none", plays: 0, watch_seconds: 0 }); });
  for (const row of [...recap.top_shows, ...recap.top_movies]) Object.assign(row, { watch_seconds: null, in_library: false, year: null });
  for (const row of recap.top_episodes) Object.assign(row, { show: null, season: null, number: null });
  for (const list of ["top_shows", "top_movies", "top_genres"]) recap[list].length = 1;
  recap.comparisons = [{ kind: "last_year", value: -0.2 }];
  const drawn = drawAll(recap);
  assert.ok(drawn["summary story"].join(" ").includes("so far"));
  assert.ok(drawn["comparisons story"].join(" ").includes("less than last year"));
});

test("text always fits its space", () => {
  const canvas = fakeCanvas(), p = new Paint(canvas.getContext("2d"), 1080, 1920);
  for (const text of ["Short", "Medium length title", "W".repeat(400)]) {
    const fitted = p.fit(text, 300, 60, 40, {});
    assert.ok(p.width(fitted.text, fitted.size, {}) <= 300 && fitted.size >= 40, text);
  }
  p.paragraph("one two three four five six seven eight nine ten", 0, 0, { size: 60, max: 300, lines: 3 });
  assert.equal(canvas.said.length, 3);
});
