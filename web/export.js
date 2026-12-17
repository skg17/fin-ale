// Saving and sharing images. They are drawn and packed here, and never uploaded.
import { drawCard, makeCards, SIZES } from "./cards.js";
import { $, el } from "./dom.js";
import { count, list } from "./words.js";
import { zip } from "./zip.js";

let recap, art, files = [];

const size = () => document.querySelector("[name=size]:checked").value;
const chosen = () => {
  const ids = new Set([...$("export-cards").querySelectorAll(":checked")].map((box) => box.value));
  return makeCards(recap, { art, showName: $("export-name").checked }).filter((card) => ids.has(card.id));
};

export function openExport(theRecap, theArt) {
  [recap, art] = [theRecap, theArt];
  $("export-cards").replaceChildren(...makeCards(recap).map((card) => el("label", { className: "check" },
    // Other people's viewing stays out unless it is asked for.
    el("input", { type: "checkbox", value: card.id, checked: card.id !== "household" }),
    el("span", { textContent: card.name }))));
  $("export-name").checked = false;
  $("export-name-row").hidden = !recap.person.name;
  $("export-status").textContent = "";
  $("export").showModal();
  refresh();
}

async function refresh() {
  const [first] = chosen();
  $("save-images").disabled = $("share-images").disabled = !first;
  const canvas = $("export-preview");
  canvas.hidden = !first;
  if (first) await drawCard(canvas, first, size());
}

async function render() {
  const canvas = document.createElement("canvas"), out = [];
  [canvas.width, canvas.height] = SIZES[size()];
  for (const [i, card] of chosen().entries()) {
    await drawCard(canvas, card, size());
    const blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
    if (!blob) throw new Error("no image");
    const number = String(i + 1).padStart(2, "0");
    out.push(new File([blob], `fin-ale-${recap.year}-${number}-${card.id}.png`, { type: "image/png" }));
  }
  return out;
}

async function working(button, action) {
  button.disabled = true;
  $("export-status").textContent = "Making the images…";
  try { $("export-status").textContent = await action() ?? ""; }
  catch { $("export-status").textContent = "The images couldn't be made. Try fewer cards."; }
  button.disabled = false;
}

async function save() {
  const images = await render();
  let [file] = images, name = file.name;
  if (images.length > 1) {
    name = `fin-ale-${recap.year}.zip`;
    file = zip(await Promise.all(images.map(async (image) => (
      { name: image.name, bytes: new Uint8Array(await image.arrayBuffer()) }))));
  }
  const url = URL.createObjectURL(file);
  el("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
  return images.length > 1 ? `${images.length} images saved as ${name}.` : `Saved as ${name}.`;
}

// Images are made before the question is asked, because browsers only open the share sheet
// straight after a press.
async function prepareShare() {
  files = await render();
  const names = chosen().map((card) => card.name.toLowerCase());
  const named = $("export-name").checked && !$("export-name-row").hidden
    && chosen().some((card) => card.id === "intro");
  $("share-what").textContent = `${count(files.length, "image")}: ${list(names)}. `
    + `They show what was watched and for how long${named ? `, and the name ${recap.person.name}` : ", without a name"}.`;
  $("share-now").textContent = canShare() ? "Share" : "Copy image";
  $("confirm-share").showModal();
}
const canShare = () => Boolean(navigator.canShare?.({ files }));

async function share() {
  $("confirm-share").close();
  try {
    if (canShare()) {
      await navigator.share({ files });
      $("export-status").textContent = "";
    } else {
      await navigator.clipboard.write([new ClipboardItem({ "image/png": files[0] })]);
      $("export-status").textContent = "Copied. Paste it wherever you like.";
    }
  } catch (err) {
    $("export-status").textContent = err.name === "AbortError" ? "" : "That didn't work here. Save the images instead.";
  }
  files = [];
}

$("export").addEventListener("change", refresh);
$("save-images").addEventListener("click", ({ target }) => working(target, save));
$("share-images").addEventListener("click", ({ target }) => working(target, async () => {
  const test = new File([""], "x.png", { type: "image/png" });
  if (!navigator.canShare?.({ files: [test] }) && chosen().length > 1) {
    return "This browser can copy one image at a time. Choose a single card, or save them all.";
  }
  await prepareShare();
}));
$("share-now").addEventListener("click", share);
$("confirm-share").addEventListener("close", () => { if ($("export-status").textContent.startsWith("Making")) $("export-status").textContent = ""; });
