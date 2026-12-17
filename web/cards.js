// The recap cards. Each is drawn on a canvas, so what is saved is exactly what is on screen, and
// each has the same content as plain text for anyone who can't see it.
import { BLUE, FONTS, INK, MUSTARD, PAPER, Paint, RED, TEAL } from "./paint.js";
import { count, dayMonth, dayMonthYear, duration, hourRange, long, month, number, percent,
  short, weekday, weekdayDayMonth } from "./words.js";

export const SIZES = { story: [1080, 1920], square: [1080, 1080] };

// The ids whose artwork the cards can use.
export function artIds(recap) {
  return [...recap.top_shows.map((s) => s.series_id), ...recap.top_movies.map((m) => m.item_id),
    ...recap.top_episodes.slice(0, 1).map((e) => e.series_id)].filter(Boolean);
}

// showName: put the person's name on the first card.
export function makeCards(recap, { art = new Map(), showName = true } = {}) {
  const has = (field) => !recap.flags[field].missing;
  return [
    intro(recap, art, showName),
    total(recap),
    has("top_shows") && shows(recap, art),
    has("top_movies") && movies(recap, art),
    has("top_episodes") && episodes(recap, art),
    has("busiest_month") && months(recap),
    has("busiest_hour") && hours(recap),
    has("top_genres") && genres(recap),
    has("comparisons") && comparisons(recap),
    has("household") && recap.household.people > 1 && household(recap),
    summary(recap),
  ].filter(Boolean);
}

export async function drawCard(canvas, card, size = "story", moment = 1) {
  await Promise.all(FONTS.map((font) => document.fonts.load(font)));
  paintCard(canvas, card, size, moment);
}
export function paintCard(canvas, card, size = "story", moment = 1) {
  const [width, height] = SIZES[size];
  if (canvas.width !== width || canvas.height !== height) Object.assign(canvas, { width, height });
  const p = new Paint(canvas.getContext("2d"), width, height, moment);
  p.fill(card.color);
  card.draw(p);
}

const soFar = (recap) => (recap.period.so_far ? " so far" : "");

function covered({ period }) {
  if (period.complete) return "";
  return `${dayMonth(period.first_day)} to ${dayMonthYear(period.last_day)}`;
}

const estimate = ({ plays, plays_with_time }) => plays_with_time < plays
  ? `Estimated, from ${plays_with_time.toLocaleString("en")} of ${count(plays, "play")}`
  : "Estimated watch time";

function intro(recap, art, showName) {
  const name = showName && recap.person.name;
  const title = name ? `${name}'s year on Jellyfin` : "A year on Jellyfin";
  const pictures = artIds(recap).map((id) => art.get(id)).filter(Boolean).slice(0, 3);
  return {
    id: "intro", name: "Opening title", color: INK,
    text: [`${title}: ${recap.year}${soFar(recap)}.`, covered(recap)],
    draw(p) {
      const { W, H, m, square } = p, low = square ? 560 : 1000;
      const a = p.step(0), b = p.step(1), c = p.step(2);
      p.shape([[0, 0], [W, 0], [W, low * 0.78 * a], [W * 0.56, low * a], [0, low * 0.7 * a]], RED);
      const h = low * 0.56, w = h * 0.67;
      p.poster(pictures[0], "", m + (1 - b) * -700, low * 0.09, w, h, 3, MUSTARD, MUSTARD);
      p.poster(pictures[1], "", m + w + 50, low * 0.17 - (1 - c) * 900, w * 0.86, h * 0.86, 5, BLUE, BLUE);
      p.poster(pictures[2], "", m + w * 1.86 + 100 + (1 - b) * 700, low * 0.08, w * 0.8, h * 0.8, 8, TEAL, TEAL);
      if (!pictures[0]) {
        const x = m + (1 - b) * -700 + w * 0.34, y = low * 0.09 + h * 0.32;
        p.shape([[x, y], [x + w * 0.42, y + h * 0.17], [x + 12, y + h * 0.36]], INK);
      }
      const base = square ? 800 : 1390;
      p.text(String(recap.year), m - 8, base, { size: square ? 300 : 470, color: PAPER, max: W - m * 2 });
      p.paragraph(title + soFar(recap), m, base + (square ? 80 : 110),
        { size: square ? 60 : 84, color: MUSTARD, max: W - m * 2, lines: 2, weight: 400 });
      p.foot(covered(recap), PAPER);
    },
  };
}

function total(recap) {
  const timed = recap.watch_seconds != null;
  const big = timed ? duration(recap.watch_seconds)
    : { figure: recap.plays.toLocaleString("en"), unit: recap.plays === 1 ? "play" : "plays" };
  const line = timed ? `${big.unit} in front of the screen` : `${big.unit} in ${recap.year}`;
  const plays = timed ? `Across ${count(recap.plays, "play")}.` : "";
  const quiet = recap.flags.top_shows.missing === "too_few_plays" ? "A quiet year." : "";
  const note = timed ? estimate(recap) : "No end times, so no watch time";
  return {
    id: "total", name: "Total watch time", color: RED,
    text: [`${timed ? "About " : ""}${big.figure} ${line}.`, plays, quiet, note],
    draw(p) {
      const { W, m, square } = p, low = square ? 380 : 700, a = p.step(0), b = p.step(1);
      p.shape([[0, 0], [W, 0], [W, low * 0.8 * a], [W * 0.58, low * a], [0, low * 0.72 * a]], INK);
      const s = low / 700;
      const x = m - (1 - b) * 900;
      p.shape([[x, 170 * s], [x + 480 * s, 110 * s], [x + 440 * s, 500 * s], [x + 40 * s, 540 * s]], PAPER);
      p.shape([[x + 175 * s, 235 * s], [x + 335 * s, 315 * s], [x + 185 * s, 420 * s]], RED);
      const y = 120 * s - (1 - p.step(2)) * 500;
      p.shape([[W - 360 * s, y], [W - 120 * s, y + 44 * s], [W - 160 * s, y + 260 * s], [W - 400 * s, y + 220 * s]], MUSTARD);
      const base = square ? 730 : 1290;
      p.text(big.figure, m - 10, base, { size: square ? 400 : 640, max: W - m * 2 + 20, min: 180 });
      const under = p.paragraph(line, m, base + (square ? 84 : 130),
        { size: square ? 64 : 88, max: W - m * 2, lines: 2, weight: 400 });
      p.text([plays, quiet].filter(Boolean).join(" "), m, under + (square ? 0 : 30), { size: square ? 38 : 46, body: true });
      p.foot(note);
    },
  };
}

function shows(recap, art) {
  const rows = recap.top_shows;
  const most = Math.max(...rows.map((s) => s.watch_seconds ?? 0), 1);
  const colors = [RED, TEAL, INK, INK, INK];
  return {
    id: "shows", name: "Top shows", color: MUSTARD,
    text: ["You kept coming back to:", ...rows.map((s, i) => `${i + 1}. ${s.title}, `
      + (s.watch_seconds == null ? count(s.plays, "play") : `about ${long(s.watch_seconds)}`)
      + `, ${count(s.episodes, "episode")}`), gone(rows), "Estimated watch time"],
    draw(p) {
      const { W, m, square } = p;
      const top = p.headline("You kept coming back to") + (square ? 60 : 110);
      const gap = square ? 14 : 34, each = Math.min((p.floor - top) / rows.length - gap, 230);
      rows.forEach((show, i) => {
        const y = top + i * (each + gap), tile = (each - 24) * 0.68, s = p.step(i + 1);
        const least = m + tile + 40;
        const full = least + (W - m * 0.6 - least) * ((show.watch_seconds ?? 0) / most);
        const w = full * s, slant = each * 0.12;
        p.shape([[0, y + slant * 0.3], [w, y - slant * 0.3], [w - slant, y + each - slant * 0.2], [0, y + each]], colors[i]);
        if (s < 0.6) return;
        p.poster(art.get(show.series_id), show.title, m, y + 12, tile, each - 24, i, PAPER);
        const size = Math.min(each * 0.36, 74), small = Math.min(each * 0.24, 44);
        // The title goes inside the bar if there is more room there than after it.
        const inside = full - least - 40 > W - m * 0.6 - full - 20;
        const x = inside ? least : full + 24, color = inside ? (colors[i] === RED ? INK : PAPER) : INK;
        const max = (inside ? full - 40 : W - m * 0.6) - x;
        if (p.width(show.title, size * 0.7) <= max) {
          p.text(show.title, x, y + each * 0.47, { size, color, max });
        } else {
          p.paragraph(show.title, x, y + each * 0.3, { size: each * 0.26, color, max, lines: 2, leading: 1, min: each * 0.2 });
        }
        p.text(`${show.watch_seconds == null ? count(show.plays, "play") : long(show.watch_seconds)}, ${count(show.episodes, "episode")}`,
          x, y + each * 0.84, { size: small, color, max, weight: 400, min: small * 0.6 });
      });
      p.foot([gone(rows), "Estimated watch time"].filter(Boolean).join(". "));
    },
  };
}

const gone = (rows) => {
  const missing = rows.filter((row) => !row.in_library).length;
  return missing ? `${missing} no longer in the library` : "";
};

function movies(recap, art) {
  const rows = recap.top_movies, [first, ...rest] = rows;
  const title = first.plays > 1 ? "Movies you put on again" : "Movies you watched";
  const label = (movie) => [movie.year, count(movie.plays, "play")].filter(Boolean).join(", ");
  return {
    id: "movies", name: "Top movies", color: BLUE,
    text: [`${title}:`, ...rows.map((v, i) => `${i + 1}. ${v.title}, ${label(v)}`), gone(rows)],
    draw(p) {
      const { W, m, square } = p;
      const top = p.headline(title) + (square ? 50 : 90);
      const h = square ? 360 : 690, w = h * 0.67, a = p.step(0);
      const x = m - (1 - a) * 800;
      p.shape([[0, top + h * 0.3], [W * a, top + h * 0.16], [W * a, top + h * 0.8], [0, top + h * 0.9]], TEAL);
      p.poster(art.get(first.item_id), first.title, x, top, w, h, 2, MUSTARD);
      const tx = m + w + 50;
      if (a > 0.5) {
        const size = square ? 72 : 92;
        const y = p.paragraph(first.title, tx, top + h * 0.3 + size, { size, color: PAPER, max: W - tx - m * 0.6, lines: 3 });
        p.text(label(first), tx, y, { size: square ? 40 : 48, color: PAPER, weight: 400, max: W - tx - m * 0.6 });
      }
      const y = top + h + (square ? 46 : 80);
      if (square) {
        rest.slice(0, 4).forEach((movie, i) => {
          const half = (W - m * 2 - 40) / 2, cx = m + (i % 2) * (half + 40), cy = y + 40 + Math.floor(i / 2) * 108;
          p.text(movie.title, cx, cy, { size: 46, max: half });
          p.text(label(movie), cx, cy + 38, { size: 30, body: true, max: half });
        });
      } else {
        const gap = 32, each = (W - m * 2 - gap * 3) / 4, tall = each * 1.5;
        rest.forEach((movie, i) => {
          const cx = m + i * (each + gap), s = p.step(i + 2);
          p.poster(art.get(movie.item_id), movie.title, cx, y + (1 - s) * 900, each, tall, i + 4, [RED, INK, MUSTARD, TEAL][i],
            [INK, PAPER, INK, PAPER][i]);
          if (s < 0.9) return;
          const under = p.paragraph(movie.title, cx, y + tall + 60, { size: 40, max: each, lines: 2 });
          p.text(count(movie.plays, "play"), cx, under, { size: 30, body: true, max: each });
        });
      }
      p.foot(gone(rows));
    },
  };
}

function episodes(recap, art) {
  const rows = recap.top_episodes.filter((e) => e.plays > 1).slice(0, 3), [first, ...rest] = rows;
  const where = (e) => [e.show, e.season != null && e.number != null && `S${e.season} E${e.number}`]
    .filter(Boolean).join(", ");
  return {
    id: "episodes", name: "Most replayed episode", color: RED,
    text: ["The one you replayed:", ...rows.map((e) => `${e.title} (${where(e)}), ${count(e.plays, "play")}`)],
    draw(p) {
      const { W, m, square } = p;
      const top = p.headline("The one you replayed") + (square ? 50 : 100);
      const h = square ? 330 : rest.length ? 560 : 760, a = p.step(0);
      p.shape([[W, top - 20], [W - (W - m) * a, top + 30], [W - (W - m - 40) * a, top + h], [W, top + h + 40]], INK);
      const ph = h * 0.72, pw = ph * 0.67;
      if (a > 0.6) p.poster(art.get(first.series_id), first.show ?? first.title, m + 70, top + h * 0.16, pw, ph, 6, MUSTARD);
      const s = p.step(2), big = square ? 270 : 420;
      p.text(`${first.plays}x`, m + pw + 130, top + h * 0.5 + big * 0.36 + (1 - s) * 60,
        { size: big * (0.6 + 0.4 * s), color: PAPER, max: W - m * 2 - pw - 90, min: 80 });
      const size = square ? 72 : 108;
      let y = p.paragraph(first.title, m, top + h + (square ? 120 : 190), { size, max: W - m * 2, lines: 2 });
      p.text(where(first), m, y - size * 0.36, { size: square ? 36 : 46, body: true, max: W - m * 2 });
      y += square ? 40 : 90;
      for (const e of rest) {
        if (y + 40 > p.floor) break;
        p.text(`${e.plays}x  ${e.title}`, m, y, { size: square ? 46 : 62, max: W - m * 2 });
        p.text(where(e), m, y + 46, { size: square ? 28 : 34, body: true, max: W - m * 2 });
        y += square ? 110 : 150;
      }
      p.foot("");
    },
  };
}

function months(recap) {
  const peak = recap.busiest_month, date = recap.busiest_date;
  const most = Math.max(...recap.months.map((v) => v.watch_seconds), 1);
  const gaps = recap.months.some((v) => v.coverage === "none");
  const title = `${month(peak.month)} was your big one`;
  const biggest = `Biggest day: ${weekdayDayMonth(date.date)}, with ${long(date.watch_seconds)}.`;
  return {
    id: "months", name: "Busiest month and day", color: PAPER,
    text: [`${title}, with about ${long(peak.watch_seconds)}.`, biggest, "Estimated watch time",
      `By month: ${recap.months.filter((v) => v.coverage !== "none").map((v) => `${month(v.month)} ${long(v.watch_seconds)}`).join(", ")}.`],
    draw(p) {
      const { W, m, square } = p;
      const top = p.headline(title) + (square ? 70 : 160);
      const bottom = p.floor - (square ? 130 : 290), tall = bottom - top, each = (W - m * 2) / 12;
      recap.months.forEach((v, i) => {
        const x = m + i * each, big = v.month === peak.month;
        const h = (big ? tall : tall * v.watch_seconds / most) * p.step(i * 0.5);
        if (v.coverage !== "none") {
          const [a, b, c, d] = p.cut(x + 5, bottom - h, each - 10, h, i, 14);
          p.shape([a, b, [c[0], bottom], [d[0], bottom]], big ? RED : i % 2 ? INK : TEAL);
        } else p.shape([[x + 8, bottom - 5], [x + each - 8, bottom - 5], [x + each - 8, bottom], [x + 8, bottom]], BLUE);
        p.text(month(v.month)[0], x + each / 2, bottom + 56, { size: 46, align: "center", weight: big ? 900 : 400 });
      });
      p.text(short(peak.watch_seconds), m + (peak.month - 0.5) * each, top - 22,
        { size: 52, align: peak.month > 10 ? "right" : peak.month < 3 ? "left" : "center" });
      p.paragraph(biggest, m, bottom + (square ? 122 : 180), { size: square ? 34 : 46, max: W - m * 2, lines: 2, body: true, leading: 1.35 });
      p.foot(gaps ? "Estimated. Pale months aren't in the log" : "Estimated watch time");
    },
  };
}

function hours(recap) {
  const peak = recap.busiest_hour, most = Math.max(...recap.hour_seconds, 1);
  const title = `${hourRange(peak.hour)} is your hour`;
  const days = `${weekday(recap.busiest_weekday.weekday)}s most of all.`;
  return {
    id: "hours", name: "Favourite time of day", color: TEAL,
    text: [`${title}.`, days, `Times are in ${place(recap.time_zone)} time.`],
    draw(p) {
      const { W, m, square } = p;
      const top = p.headline(title, PAPER) + 20;
      const bottom = p.floor - (square ? 60 : 130), cx = W / 2, cy = (top + bottom) / 2 + 10;
      const outer = Math.min((bottom - top) / 2, W / 2 - 60), inner = outer * 0.36;
      recap.hour_seconds.forEach((seconds, hour) => {
        const s = p.step(hour * 0.18), r = inner + 10 + (outer - inner - 10) * (seconds / most) * s;
        const at = (radius, turn) => {
          const angle = ((hour + 0.5 + turn) / 24) * 2 * Math.PI - Math.PI / 2;
          return [cx + radius * Math.cos(angle), cy + radius * Math.sin(angle)];
        };
        p.shape([at(inner, -0.42), at(r, -0.42), at(r * 1.015, 0.42), at(inner, 0.42)], hour === peak.hour ? MUSTARD : PAPER);
      });
      // The clock face goes inside the ring, where the bars can't reach it.
      const label = { size: Math.min(inner * 0.25, 40), color: PAPER, weight: 400 };
      p.text("midnight", cx, cy - inner * 0.62, { ...label, align: "center" });
      p.text("noon", cx, cy + inner * 0.8, { ...label, align: "center" });
      p.text("6 AM", cx + inner * 0.86, cy + 12, { ...label, align: "right" });
      p.text("6 PM", cx - inner * 0.86, cy + 12, { ...label, align: "left" });
      p.text(days, m, p.floor + (square ? 10 : 0), { size: square ? 52 : 72, color: PAPER, max: W - m * 2 });
      p.foot(`In ${place(recap.time_zone)} time`, PAPER);
    },
  };
}
const place = (zone) => zone.split("/").at(-1).replaceAll("_", " ");

function genres(recap) {
  const rows = recap.top_genres.slice(0, 4).map((g) => ({ name: g.name, share: g.share }));
  const rest = recap.top_genres.slice(4).reduce((sum, g) => sum + g.share, 0);
  if (rest > 0.005) rows.push({ name: "Everything else", share: rest });
  const title = `Mostly ${rows[0].name}`;
  const note = recap.genre_coverage < 0.995
    ? `Genres are known for ${percent(recap.genre_coverage)} of watch time` : "By estimated watch time";
  const colors = [[RED, INK], [TEAL, PAPER], [INK, PAPER], [BLUE, INK], [PAPER, INK]];
  return {
    id: "genres", name: "Top genres", color: MUSTARD,
    text: [`${title}.`, ...rows.map((g) => `${g.name}: ${percent(g.share)}`), note],
    draw(p) {
      const { W, m, square } = p;
      const top = p.headline(title) + (square ? 50 : 100), tall = p.floor - top;
      // Every band keeps enough height for its name. The rest is shared out by genre.
      const least = square ? 78 : 130, spare = tall - least * rows.length;
      const sum = rows.reduce((n, g) => n + g.share, 0);
      let y = top;
      rows.forEach((g, i) => {
        const h = least + spare * (g.share / sum), s = p.step(i), [color, letter] = colors[i];
        const tilt = (n) => (n === 0 || n === rows.length ? 0 : (n % 2 ? 22 : -18));
        const x = (i % 2 ? 1 : -1) * (1 - s) * W;
        p.shape([[x, y + tilt(i)], [x + W, y - tilt(i)], [x + W, y + h - tilt(i + 1) + 1], [x, y + h + tilt(i + 1) + 1]], color);
        const size = Math.min(h * 0.56, square ? 100 : 150), base = y + h / 2 + size * 0.34;
        const w = p.text(percent(g.share), x + W - m, base, { size, color: letter, align: "right" });
        p.text(g.name, x + m, base, { size, color: letter, max: W - m * 2 - w - 40, min: size * 0.36 });
        y += h;
      });
      p.foot(note);
    },
  };
}

const FACTS = {
  last_year: (v) => [percent(Math.abs(v)), v < 0 ? "less than last year" : "more than last year"],
  days_non_stop: (v) => [number(v), v === 1 ? "day without a break" : "days without a break"],
  moon_trips: (v) => [number(v), "trips to the Moon and back, at Apollo 11's pace"],
  space_station_laps: (v) => [number(v), "laps of Earth on the space station"],
};

function comparisons(recap) {
  const facts = recap.comparisons.map(({ kind, value }) => FACTS[kind](value));
  return {
    id: "comparisons", name: "Fun comparisons", color: INK,
    text: ["That's the same as:", ...facts.map((f) => f.join(" "))],
    draw(p) {
      const { W, m, square } = p;
      const r = square ? 300 : 520, c = p.c, cx = W * 0.86, cy = square ? 250 : 420, s = p.step(0);
      c.beginPath(); c.arc(cx, cy, r * 0.62 * s, 0, 7); c.fillStyle = TEAL; c.fill();
      c.save(); c.clip();
      p.shape([[cx - r * 0.5, cy - r * 0.2], [cx - r * 0.05, cy - r * 0.42], [cx + r * 0.1, cy], [cx - r * 0.3, cy + r * 0.16]], BLUE);
      p.shape([[cx - r * 0.2, cy + r * 0.3], [cx + r * 0.2, cy + r * 0.18], [cx + r * 0.1, cy + r * 0.6]], BLUE);
      c.restore();
      c.lineWidth = square ? 6 : 9; c.strokeStyle = MUSTARD; c.setLineDash([26, 20]);
      c.beginPath(); c.ellipse(cx, cy, r * 0.98, r * 0.8, -0.4, 0, Math.PI * 2 * s); c.stroke(); c.setLineDash([]);
      p.paragraph("Put another way", m, square ? 150 : 250, { size: square ? 92 : 130, color: PAPER, max: W * 0.45, lines: 3 });
      const top = square ? 480 : 930, each = (p.floor - top) / Math.max(facts.length, 2);
      facts.forEach(([figure, words], i) => {
        const y = top + i * each, size = Math.min(each * 0.62, 200), a = p.step(i + 1);
        p.text(figure, m - (1 - a) * 900, y + size * 0.8, { size, color: [RED, MUSTARD, BLUE][i] });
        p.text(words, m - (1 - a) * 900, y + size * 0.8 + (square ? 40 : 64), { size: square ? 34 : 46, color: PAPER, body: true, max: W - m * 2 });
      });
      p.foot("Estimated watch time", PAPER);
    },
  };
}

function household(recap) {
  const h = recap.household, share = h.person_share ?? 0;
  const title = `${percent(share)} of the household's watching was yours`;
  const all = `${count(h.people, "person", "people")} watched for about ${long(h.watch_seconds)}.`;
  return {
    id: "household", name: "Household total", color: BLUE,
    text: [`${title}.`, all, "Estimated watch time"],
    draw(p) {
      const { W, m, square } = p;
      const top = p.headline(title) + (square ? 50 : 110);
      const bottom = p.floor - (square ? 90 : 200), w = Math.min(W - m * 2, (bottom - top) * 1.15), h1 = bottom - top;
      const x = (W - w) / 2, frame = p.cut(x, top, w, h1, 4, 34);
      p.shape(frame, INK);
      const screen = p.cut(x + 44, top + 44, w - 88, h1 - 88, 9, 20);
      p.shape(screen, PAPER);
      p.c.save(); p.path(screen); p.c.clip();
      const level = bottom - 44 - (h1 - 88) * share * p.step(1);
      p.shape([[0, level + 16], [W, level - 16], [W, bottom], [0, bottom]], RED);
      p.c.restore();
      p.paragraph(all, m, bottom + (square ? 76 : 120), { size: square ? 46 : 64, max: W - m * 2, lines: 2 });
      p.foot("Estimated watch time");
    },
  };
}

function summary(recap) {
  const tiles = [
    recap.watch_seconds != null ? ["Watched", long(recap.watch_seconds)] : null,
    ["Plays", recap.plays.toLocaleString("en")],
    recap.top_shows[0] && ["Top show", recap.top_shows[0].title],
    recap.top_movies[0] && ["Top movie", recap.top_movies[0].title],
    recap.top_genres[0] && ["Top genre", recap.top_genres[0].name],
    recap.busiest_hour && ["Favourite hour", hourRange(recap.busiest_hour.hour)],
  ].filter(Boolean);
  const title = `That was ${recap.year}${soFar(recap)}`;
  const colors = [[RED, INK], [INK, PAPER], [TEAL, PAPER], [MUSTARD, INK], [BLUE, INK], [INK, PAPER]];
  return {
    id: "summary", name: "Summary", color: PAPER,
    text: [`${title}.`, ...tiles.map(([label, value]) => `${label}: ${value}`), covered(recap)],
    draw(p) {
      const { W, m, square } = p;
      const top = p.headline(title) + (square ? 40 : 90), gap = 18;
      // Two short tiles share a row. Titles get a row each.
      const wide = new Set(["Top show", "Top movie"]), lines = [];
      for (const [i, tile] of tiles.entries()) {
        const last = lines.at(-1);
        if (!wide.has(tile[0]) && last?.length === 1 && !wide.has(last[0].tile[0])) last.push({ tile, i });
        else lines.push([{ tile, i }]);
      }
      const h = Math.min((p.floor - top) / lines.length - gap, 330);
      lines.forEach((line, row) => line.forEach(({ tile: [label, value], i }, column) => {
        const w = (W - m * 1.2 - gap * (line.length - 1)) / line.length;
        const x = m * 0.6 + column * (w + gap), y = top + row * (h + gap) + (1 - p.step(i)) * 1200;
        const [color, letter] = colors[i];
        p.shape(p.cut(x, y, w, h, i + 2, 16), color);
        p.text(label, x + 36, y + h * 0.3, { size: Math.min(h * 0.2, 40), color: letter, body: true, weight: 700, max: w - 72 });
        p.text(value, x + 36, y + h * 0.76, { size: Math.min(h * 0.46, 120), color: letter, max: w - 72, min: 36 });
      }));
      p.foot(covered(recap) || "Estimated watch time");
    },
  };
}

