// The screens before and after the recap, and what moves between them.
import { advise, readAddress, readBrowser } from "./address.js";
import { artIds, drawCard, makeCards } from "./cards.js";
import { $, el, say } from "./dom.js";
import { openExport } from "./export.js";
import { cancelRequests, loadArt } from "./jellyfin.js";
import { play } from "./player.js";
import { python, startPython, stopPython } from "./python.js";
import { keep, remove, removeAll, savedRecaps } from "./saved.js";
import { dayMonthYear, count } from "./words.js";

const SCREENS = ["welcome", "explain", "connect", "choose", "progress", "recap", "end"];
const browser = readBrowser();

// All of this lives in the tab. Only saved.js writes anything down, and only when asked.
// The key isn't here: it stays in its box until it is sent, then in the worker.
let server = null; // { base, name, logStarts, users }
let loaded = null; // { year, zone, active }, what the worker has read
let current = null; // { recap, art, kind: "own" | "saved" | "example" }
let run = 0; // goes up when work is cancelled, so late answers are ignored

// ---- Moving between screens ----

function show(screen, { remember = true } = {}) {
  for (const id of SCREENS) $(id).hidden = id !== screen;
  document.querySelector(".bar").hidden = screen === "recap";
  if (remember) history.pushState({ screen }, "");
  scrollTo(0, 0);
  if (screen === "welcome") listSaved();
  ($(screen).querySelector("h1") ?? $("next")).focus({ preventScroll: true });
}

addEventListener("popstate", ({ state }) => {
  stopWork();
  for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
  let screen = state?.screen ?? "welcome";
  if (screen === "progress" || (screen === "choose" && !server)) screen = server ? "choose" : "welcome";
  if (["recap", "end"].includes(screen) && !current) screen = "welcome";
  show(screen, { remember: false });
});

for (const box of document.querySelectorAll("[data-reads]")) box.append($("reads-text").content.cloneNode(true));
for (const button of document.querySelectorAll("[data-open]")) {
  button.addEventListener("click", () => $(button.dataset.open).showModal());
}
for (const button of document.querySelectorAll("[data-close]")) {
  button.addEventListener("click", () => button.closest("dialog").close());
}

// ---- Welcome ----

const example = fetch("example.json").then((r) => r.json());
example.then((recap) => drawCard($("poster"), makeCards(recap).find((c) => c.id === "total")));

if (browser.hosted && browser.engine === "webkit") {
  const where = browser.ios ? "On an iPhone or iPad" : "In Safari";
  say($("early-warning"), `${where}, your server needs an https:// address. Home addresses like `
    + "http://192.168.1.20:8096 only work in Chrome, Edge or Brave on a computer.");
  $("browser-note").replaceChildren(
    el("strong", { textContent: `${where}, use an https:// address` }),
    el("p", { textContent: "A home address like http://192.168.1.20:8096 is blocked here. It works in Chrome, Edge or Brave on a computer." }));
  $("browser-note").hidden = false;
}

$("begin").addEventListener("click", () => { startPython(); show("explain"); });
$("explained").addEventListener("click", () => show("connect"));
$("example").addEventListener("click", async () => {
  current = { recap: await example, art: new Map(), kind: "example" };
  openRecap();
});

function listSaved() {
  const all = savedRecaps();
  $("saved").hidden = !all.length;
  $("saved-list").replaceChildren(...all.map((entry) => {
    const who = `${entry.recap.person.name ?? "Someone"}, ${entry.recap.year}`;
    const open = el("button", { textContent: "Open", onclick: () => {
      current = { recap: entry.recap, art: new Map(), kind: "saved" };
      openRecap();
    } });
    const forget = el("button", { textContent: "Delete", onclick: () => { remove(entry); listSaved(); } });
    open.setAttribute("aria-label", `Open ${who}`);
    forget.setAttribute("aria-label", `Delete ${who}`);
    return el("li", {}, el("span", { textContent: `${who}. Made ${dayMonthYear(entry.made.slice(0, 10))}` }), open, forget);
  }));
}

// ---- Connect ----

function readForm() {
  const address = readAddress($("url").value);
  const advice = address && advise(address, browser);
  $("url-advice").replaceChildren();
  if (advice) {
    const text = [el("strong", { textContent: advice.title }), el("p", { textContent: advice.text })];
    if (advice.help) {
      text.push(el("button", { type: "button", className: "plain", textContent: "How to get an https:// address",
        onclick: () => $("addresses").showModal() }));
    }
    $("url-advice").append(el("div", { className: `note ${advice.level}` }, ...text));
  }
  $("connect-button").textContent = advice?.level === "stop" ? "Try anyway" : "Connect";
  $("key-goes").textContent = address ? `Your key will be sent only to ${address.host}.` : "";
  return address;
}
$("url").addEventListener("change", readForm);
$("url").addEventListener("input", () => { if ($("key-goes").textContent || readAddress($("url").value)) readForm(); });

$("show-key").addEventListener("click", () => {
  const hide = $("key").type === "text";
  $("key").type = hide ? "password" : "text";
  $("show-key").textContent = hide ? "Show" : "Hide";
  $("show-key").setAttribute("aria-pressed", !hide);
});

$("connect-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  say($("connect-error"), "");
  const address = readForm();
  if (!address) {
    say($("connect-error"), "Enter the whole address, such as https://jellyfin.example.com or http://192.168.1.20:8096.");
    return $("url").focus();
  }
  if (!$("key").value.trim()) {
    say($("connect-error"), "Enter the API key.");
    return $("key").focus();
  }
  const mine = ++run, button = $("connect-button");
  button.disabled = true;
  button.textContent = "Connecting…";
  try {
    const url = $("url").value.trim();
    const found = await python("connect", { url, key: $("key").value.trim() });
    if (mine !== run) return;
    server = { base: address.url.origin + address.url.pathname.replace(/\/+$/, ""), name: found.server,
      logStarts: found.log_starts, users: found.users };
    loaded = null;
    if (!server.logStarts || !server.users.length) {
      throw Object.assign(new Error("This server hasn't recorded anything yet. Jellyfin's activity log fills up as people watch, so come back later."), { kind: "Empty" });
    }
    $("key").value = "";
    $("key").type = "password";
    $("show-key").textContent = "Show";
    fillChoices();
    show("choose");
  } catch (err) {
    if (mine === run) say($("connect-error"), explain(err, address));
  } finally {
    button.disabled = false;
    button.textContent = "Connect";
  }
});

function explain(err, address) {
  if (err.kind !== "BrowserBlocked") return err.message;
  const advice = address && advise(address, browser);
  if (advice && advice.level !== "info") return `${err.message} ${advice.text}`;
  const permission = advice ? " If it asked about your local network, choose Allow. If you blocked it earlier, "
    + "click the icon beside this page's address, allow local network access, and reload." : "";
  return `${err.message} Check the address and port, and that the server is on.${permission} If a proxy sits in front `
    + "of Jellyfin, it may be refusing requests from other websites.";
}

// ---- Choose ----

const chip = (name, value, text, checked) => el("label", { className: "chip" },
  el("input", { type: "radio", name, value, checked, required: true }), el("span", { textContent: text }));

function fillChoices() {
  $("server-line").textContent = `Connected to ${server.name || "your server"}.`;
  const first = new Date(server.logStarts).getFullYear(), now = new Date();
  const years = [];
  for (let year = now.getFullYear(); year >= first; year--) years.push(year);
  // Early in the year, last year is the one people came for.
  const usual = now.getMonth() < 2 && years.length > 1 ? years[1] : years[0];
  $("years").replaceChildren(...years.map((year) =>
    chip("year", year, year === now.getFullYear() ? `${year} so far` : String(year), year === usual)));
  $("people").replaceChildren(...server.users.map((user) =>
    chip("person", user.id, user.name, server.users.length === 1)));
  const here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zones = new Set([here, ...Intl.supportedValuesOf("timeZone"), "UTC"]);
  $("zone").replaceChildren(...[...zones].map((zone) => new Option(zone.replaceAll("_", " "), zone, zone === here, zone === here)));
  say($("choose-error"), "");
  showCoverage();
}

const picked = (name) => document.querySelector(`[name=${name}]:checked`)?.value;

function showCoverage() {
  const starts = new Date(server.logStarts), year = Number(picked("year"));
  $("coverage").textContent = starts.getFullYear() === year
    ? `This server's history starts on ${dayMonthYear(server.logStarts.slice(0, 10))}, so the recap covers the year from then on.` : "";
  // Who watched anything is only known once that year has been read.
  const known = loaded?.year === year && loaded.zone === $("zone").value;
  for (const input of $("people").querySelectorAll("input")) {
    const idle = known && !loaded.active.includes(input.value);
    input.disabled = idle;
    if (idle) input.checked = false;
    input.title = idle ? `Nothing watched in ${year}` : "";
  }
}
$("choose-form").addEventListener("change", showCoverage);

$("choose-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const year = Number(picked("year")), user = picked("person"), zone = $("zone").value;
  if (!user) return say($("choose-error"), "Choose a person.");
  say($("choose-error"), "");
  const mine = ++run, fail = (message) => {
    show("choose");
    showCoverage();
    say($("choose-error"), message);
  };
  showStages();
  show("progress");
  try {
    if (loaded?.year !== year || loaded.zone !== zone) {
      loaded = null;
      const { active } = await python("load", { year, zone }, (p) => mine === run && stage(p.stage, p));
      if (mine !== run) return;
      loaded = { year, zone, active };
    }
    if (!loaded.active.includes(user)) {
      const name = server.users.find((u) => u.id === user).name;
      return fail(`Nothing watched in ${year} for ${name}. Try another year or person.`);
    }
    stage("recap");
    const recap = await python("recap", { user });
    if (mine !== run) return;
    stage("art");
    const art = await loadArt(server.base, artIds(recap));
    if (mine !== run) return;
    current = { recap, art, kind: "own" };
    openRecap();
  } catch (err) {
    if (mine === run) fail(explain(err, readAddress(server.base)));
  }
});

// ---- Progress ----

const STAGES = { history: "Reading the activity log", library: "Looking things up in your library",
  recap: "Working out the recap", art: "Fetching artwork" };

function showStages() {
  $("stages").replaceChildren(...Object.entries(STAGES).map(([id, text]) => {
    const item = el("li", { textContent: text });
    item.dataset.stage = id;
    return item;
  }));
}

function stage(name, { done = 0, total = 0 } = {}) {
  let past = true;
  for (const item of $("stages").children) {
    const now = item.dataset.stage === name;
    if (now) past = false;
    item.className = now ? "now" : past ? "done" : "";
    if (now) {
      const text = STAGES[name] + (total ? `: ${done.toLocaleString("en")} of ${total.toLocaleString("en")}` : "");
      item.textContent = text;
      if (!done) $("stage-said").textContent = STAGES[name];
    }
  }
}

function stopWork() {
  run++;
  cancelRequests();
}
$("cancel").addEventListener("click", () => { stopWork(); show("choose"); });

// ---- Recap and end ----

function openRecap() {
  show("recap");
  play(current.recap, current.art, finish);
}

function finish() {
  if (current.kind !== "own") return show("welcome");
  $("server-link").href = server.base + "/web/";
  $("kept").textContent = "";
  show("end");
}
$("leave").addEventListener("click", finish);
$("export-button").addEventListener("click", () => openExport(current.recap, current.art));
$("back-to-recap").addEventListener("click", openRecap);
$("again").addEventListener("click", () => { showCoverage(); show("choose"); });
$("keep").addEventListener("click", () => {
  $("kept").textContent = keep(current.recap)
    ? "Saved. It will be on the first page when you come back."
    : "This browser wouldn't save it. Private windows often don't.";
});

// ---- Clear data ----

$("clear-now").addEventListener("click", () => {
  const { length } = savedRecaps();
  stopWork();
  stopPython();
  removeAll();
  server = loaded = current = null;
  $("connect-form").reset();
  readForm();
  say($("connect-error"), "");
  for (const id of ["years", "people", "saved-list", "card-text", "overview", "export-cards", "server-line",
    "coverage", "share-what"]) $(id).replaceChildren();
  $("server-link").removeAttribute("href");
  for (const id of ["card", "export-preview"]) $(id).width = 0;
  $("clear").close();
  show("welcome");
  say($("early-warning"), length ? `Everything is cleared, including ${count(length, "saved recap")}.` : "Everything is cleared.");
});

history.replaceState({ screen: "welcome" }, "");
listSaved();
