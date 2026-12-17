// Shows the cards one at a time, or all at once.
import { drawCard, makeCards, paintCard } from "./cards.js";
import { $, el } from "./dom.js";
import { INK, TEAL } from "./paint.js";

const LENGTH = 1100; // milliseconds for a card to arrive
const still = matchMedia("(prefers-reduced-motion: reduce)");
let cards = [], at = 0, frame = 0, finish = () => {};

export function play(recap, art, onFinish) {
  cards = makeCards(recap, { art });
  finish = onFinish;
  $("ticks").replaceChildren(...cards.map((card, i) => {
    const tick = el("button", { onclick: () => show(i) });
    tick.setAttribute("aria-label", `${i + 1} of ${cards.length}: ${card.name}`);
    return tick;
  }));
  overview(false);
  show(0);
}

async function show(index) {
  if (!cards[index]) return;
  at = index;
  const card = cards[at], recap = $("recap"), canvas = $("card");
  cancelAnimationFrame(frame);
  recap.style.setProperty("--card", card.color);
  recap.classList.toggle("dark", card.color === INK || card.color === TEAL);
  [...$("ticks").children].forEach((tick, i) => {
    tick.classList.toggle("seen", i < at);
    if (i === at) tick.setAttribute("aria-current", "step"); else tick.removeAttribute("aria-current");
  });
  $("previous").disabled = at === 0;
  $("next").setAttribute("aria-label", at === cards.length - 1 ? "Finish" : "Next card");
  canvas.setAttribute("aria-label", card.name);
  $("card-text").replaceChildren(...card.text.filter(Boolean).map((line) => el("p", { textContent: line })));
  await drawCard(canvas, card, "story", still.matches ? 1 : 0);
  if (still.matches || cards[at] !== card) return;
  const start = performance.now();
  const tick = (now) => {
    const moment = Math.min(1, Math.max(0, (now - start) / LENGTH));
    paintCard(canvas, card, "story", moment);
    if (moment < 1) frame = requestAnimationFrame(tick);
  };
  cancelAnimationFrame(frame);
  frame = requestAnimationFrame(tick);
}

const next = () => (at === cards.length - 1 ? finish() : show(at + 1));
const previous = () => show(at - 1);

function overview(open) {
  $("overview").hidden = !open;
  $("stage").hidden = $("ticks").hidden = open;
  $("overview-button").setAttribute("aria-pressed", open);
  $("overview-button").textContent = open ? "One at a time" : "All cards";
  if (!open) return $("overview").replaceChildren();
  $("overview").replaceChildren(...cards.map((card, i) => {
    const canvas = el("canvas");
    drawCard(canvas, card);
    const button = el("button", { onclick: () => { overview(false); show(i); } }, canvas);
    button.setAttribute("aria-label", card.name);
    return button;
  }));
}

$("next").addEventListener("click", next);
$("previous").addEventListener("click", previous);
$("overview-button").addEventListener("click", () => overview($("overview").hidden));
document.addEventListener("keydown", (event) => {
  if ($("recap").hidden || !$("overview").hidden || document.querySelector("dialog[open]")) return;
  if (event.key === "ArrowRight") next();
  else if (event.key === "ArrowLeft") previous();
  else if (event.key === "Escape") finish();
});
let touch = null;
$("stage").addEventListener("touchstart", (e) => { touch = e.touches.length === 1 ? e.touches[0].clientX : null; }, { passive: true });
$("stage").addEventListener("touchend", (event) => {
  const moved = touch === null ? 0 : event.changedTouches[0].clientX - touch;
  if (Math.abs(moved) < 50) return; // a tap, which the buttons handle
  event.preventDefault();
  if (moved < 0) next(); else previous();
});
