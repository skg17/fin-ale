// The page's side of the worker, with a stand-in for the worker itself.
import assert from "node:assert/strict";
import test, { beforeEach } from "node:test";

let workers;
globalThis.Worker = class {
  constructor(url) { Object.assign(this, { url, sent: [], ended: false }); workers.push(this); }
  postMessage(message) { this.sent.push(message); }
  terminate() { this.ended = true; }
};
const { python, startPython, stopPython } = await import("../../web/python.js");
beforeEach(() => { stopPython(); workers = []; });
const settle = () => new Promise((done) => setTimeout(done));

test("answers reach the right call, with progress on the way", async () => {
  const seen = [];
  const one = python("load", { year: 2026 }, (p) => seen.push(p.done)), two = python("recap", {});
  const [worker] = workers, [first, second] = worker.sent;
  assert.equal(workers.length, 1);
  assert.deepEqual([first.name, first.args], ["load", { year: 2026 }]);
  worker.onmessage({ data: { type: "answer", id: second.id, answer: { ok: "two" } } });
  worker.onmessage({ data: { type: "progress", id: first.id, done: 4 } });
  worker.onmessage({ data: { type: "answer", id: first.id, answer: { ok: "one" } } });
  assert.deepEqual([await one, await two, seen], ["one", "two", [4]]);
});

test("a Python error keeps its kind", async () => {
  const call = python("connect", {}), [worker] = workers;
  worker.onmessage({ data: { type: "answer", id: worker.sent[0].id, answer: { error: { kind: "InvalidApiKey", message: "No." } } } });
  await assert.rejects(call, { kind: "InvalidApiKey", message: "No." });
});

test("the worker's requests are made by the page", async () => {
  globalThis.fetch = async (url, { headers }) => new Response(`${url} ${headers.Accept}`);
  startPython();
  const [worker] = workers;
  worker.onmessage({ data: { type: "fetch", id: 9, url: "https://one.example/", headers: { Accept: "json" } } });
  await settle();
  const [{ type, id, reply }] = worker.sent;
  assert.deepEqual([type, id, reply.status, new TextDecoder().decode(reply.body)], ["fetched", 9, 200, "https://one.example/ json"]);
});

test("when Python can't load, every call fails and the next one starts again", async () => {
  for (const breakIt of [(w) => w.onerror(), (w) => w.onmessage({ data: { type: "failed" } })]) {
    const calls = [python("connect", {}), python("load", {})], worker = workers.at(-1);
    breakIt(worker);
    for (const call of calls) await assert.rejects(call, { kind: "NotStarted" });
    assert.ok(worker.ended);
  }
  assert.equal(workers.length, 2);
});

test("stopping ends the worker", () => {
  startPython();
  stopPython();
  assert.ok(workers[0].ended);
});
