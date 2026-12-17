// How the page talks to the visitor's server. fetch is replaced, so nothing is sent.
import assert from "node:assert/strict";
import test, { beforeEach } from "node:test";

// Chrome's local network option. The module looks for it once, as it loads.
Request.prototype.targetAddressSpace = undefined;
const { cancelRequests, loadArt, request } = await import("../../web/jellyfin.js");

let sent, answer;
beforeEach(() => {
  sent = [];
  answer = () => new Response("ok");
  globalThis.location = { protocol: "https:" };
  globalThis.createImageBitmap = async (blob) => {
    if (!blob.type.startsWith("image/")) throw new Error("not a picture");
    return { blob };
  };
  globalThis.fetch = async (url, options) => {
    sent.push({ url, options });
    options.signal.throwIfAborted();
    return answer(url, options);
  };
});
const fails = (name) => () => { throw Object.assign(new Error("secret"), { name }); };

test("requests are read-only and carry nothing extra", async () => {
  const reply = await request("https://one.example/System", { Authorization: "key" });
  assert.deepEqual([reply.status, reply.error, new TextDecoder().decode(reply.body)], [200, null, "ok"]);
  const { signal, ...options } = sent[0].options;
  assert.ok(signal);
  assert.deepEqual(options, { method: "GET", headers: { Authorization: "key" }, credentials: "omit",
    redirect: "manual", cache: "no-store", referrerPolicy: "no-referrer" });
});

test("a redirect is reported, not followed", async () => {
  answer = () => ({ type: "opaqueredirect", status: 0 });
  const reply = await request("https://one.example/");
  assert.deepEqual([reply.status, reply.body.length, sent.length], [302, 0, 1]);
});

test("failures become a name, without their text", async () => {
  for (const name of ["TypeError", "TimeoutError"]) {
    answer = fails(name);
    assert.deepEqual(await request("https://one.example/"), { status: 0, body: null, error: name });
  }
});

test("an endless answer is cut off", async () => {
  let cancelled = false;
  const block = new Uint8Array(10_000_000);
  answer = () => new Response(new ReadableStream({
    pull(stream) { stream.enqueue(block); }, cancel() { cancelled = true; } }));
  assert.equal((await request("https://one.example/")).error, "TooMuchData");
  assert.ok(cancelled);
});

test("cancelling stops what is running, and only that", async () => {
  answer = (url, { signal }) => new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason)));
  const running = request("https://one.example/");
  cancelRequests();
  assert.equal((await running).error, "AbortError");
  answer = () => new Response("ok");
  assert.equal((await request("https://one.example/")).status, 200);
});

test("a home server is asked again as a local one, and remembered", async () => {
  answer = (url, options) => options.targetAddressSpace === "local" ? new Response("ok") : fails("TypeError")();
  assert.equal((await request("http://nas:8096/a")).status, 200);
  assert.equal((await request("http://nas:8096/b")).status, 200);
  assert.deepEqual(sent.map((s) => s.options.targetAddressSpace), [undefined, "local", "local"]);
});

test("no second try where it can't help", async () => {
  answer = fails("TypeError");
  await request("https://two.example/"); // already secure
  globalThis.location = { protocol: "http:" };
  await request("http://tv:8096/"); // run from this computer
  globalThis.location = { protocol: "https:" };
  answer = fails("TimeoutError");
  await request("http://box:8096/"); // it answered too slowly, so it can be reached
  assert.equal(sent.length, 3);
});

test("artwork is asked for once, without the key, and only by a proper id", async () => {
  const [a, b, c] = ["a", "b", "c"].map((letter) => letter.repeat(32));
  answer = (url) => url.includes(b) ? new Response("", { status: 404 })
    : new Response("x", { headers: { "Content-Type": url.includes(c) ? "text/html" : "image/png" } });
  const art = await loadArt("https://one.example/jellyfin", [a, b, c, a, "../../Users", "title:Show", ""]);
  assert.deepEqual([...art.keys()], [a]);
  assert.equal(sent.length, 3);
  for (const { url, options } of sent) {
    assert.match(url, /^https:\/\/one\.example\/jellyfin\/Items\/[abc]{32}\/Images\/Primary\?/);
    assert.deepEqual(options.headers, {});
  }
});
