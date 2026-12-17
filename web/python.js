// The page's side of worker.js.
import { request } from "./jellyfin.js";

// The only script address the page's security policy lets anything load.
const policy = globalThis.trustedTypes?.createPolicy("fin-ale", { createScriptURL: () => "worker.js" });

let worker = null;
let calls = new Map();
let nextCall = 1;

export class FinAleError extends Error {
  constructor({ kind, message }) { super(message); this.kind = kind; }
}

const NOT_STARTED = { kind: "NotStarted",
  message: "Fin-ale couldn't load. Check your connection and reload the page." };

// Called early, so the download is under way while the visitor types.
export function startPython() {
  if (worker) return;
  worker = new Worker(policy ? policy.createScriptURL("") : "worker.js", { type: "module" });
  worker.onmessage = ({ data }) => receive(data);
  worker.onerror = fail;
}

function fail() {
  for (const { reject } of calls.values()) reject(new FinAleError(NOT_STARTED));
  stopPython();
}

async function receive(data) {
  const from = worker;
  if (data.type === "failed") return fail();
  if (data.type === "fetch") {
    const reply = await request(data.url, data.headers);
    return from.postMessage({ type: "fetched", id: data.id, reply });
  }
  const call = calls.get(data.id);
  if (!call) return;
  if (data.type === "progress") return call.progress(data);
  calls.delete(data.id);
  if (data.answer.error) call.reject(new FinAleError(data.answer.error));
  else call.resolve(data.answer.ok);
}

export function python(name, args, progress = () => {}) {
  startPython();
  return new Promise((resolve, reject) => {
    const id = nextCall++;
    calls.set(id, { resolve, reject, progress });
    worker.postMessage({ type: "call", id, name, args });
  });
}

// Ends the worker, and with it every trace of the key and the history.
export function stopPython() {
  worker?.terminate();
  worker = null;
  calls = new Map();
}
