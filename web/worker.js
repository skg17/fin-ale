// Runs Fin-ale's Python code off the page's thread. It can't reach the network beyond this site:
// each request to Jellyfin is made by the page (jellyfin.js), which also asks for any permission.
import { loadPyodide } from "./pyodide/pyodide.mjs";

const waiting = new Map();
let nextFetch = 1;

function pageFetch(url, headers) {
  const id = nextFetch++;
  postMessage({ type: "fetch", id, url, headers: JSON.parse(headers) });
  return new Promise((resolve) => waiting.set(id, resolve));
}

async function start() {
  const pyodide = await loadPyodide({ indexURL: new URL("./pyodide/", import.meta.url).href });
  await pyodide.loadPackage(["pydantic", "tzdata"], { messageCallback() {} });
  const code = await fetch(new URL("./fin_ale.zip", import.meta.url));
  if (!code.ok) throw new Error("fin_ale.zip is missing");
  pyodide.unpackArchive(await code.arrayBuffer(), "zip");
  return pyodide.pyimport("fin_ale.browser").Session(pageFetch);
}

const ready = start();
ready.then(() => postMessage({ type: "ready" }), () => postMessage({ type: "failed" }));

onmessage = async ({ data }) => {
  if (data.type === "fetched") {
    waiting.get(data.id)?.(data.reply);
    waiting.delete(data.id);
    return;
  }
  const session = await ready;
  const progress = (stage, done, total) =>
    postMessage({ type: "progress", id: data.id, stage, done, total });
  const answer = await session.call(data.name, JSON.stringify(data.args), progress);
  postMessage({ type: "answer", id: data.id, answer: JSON.parse(answer) });
};
