// The files of the site, read as text: where they may load from, and what they may never do.
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import test from "node:test";

const web = new URL("../../web/", import.meta.url);
const read = (name) => readFileSync(new URL(name, web), "utf8");
const scripts = readdirSync(web).filter((name) => name.endsWith(".js"));
const html = read("index.html"), css = read("style.css");
const code = Object.fromEntries(scripts.map((name) => [name, read(name)]));
const using = (pattern) => scripts.filter((name) => pattern.test(code[name]));

test("everything the page loads is its own, and is there", () => {
  const loads = [...html.matchAll(/<(?:script|link|img)\b[^>]*?(?:src|href)="([^"]+)"/g)].map((m) => m[1]);
  const fonts = [...css.matchAll(/url\(["']?([^"')]+)/g)].map((m) => m[1]);
  const imports = scripts.flatMap((name) => [...code[name].matchAll(/from "([^"]+)"/g)].map((m) => m[1]));
  assert.ok(loads.length >= 3 && fonts.length >= 2 && imports.length > 10);
  for (const path of [...loads, ...fonts, ...imports]) {
    assert.doesNotMatch(path, /^(https?:)?\/\//, path);
    if (!path.startsWith("./pyodide/")) assert.ok(existsSync(new URL(path, web)), path); // added by the build
  }
  assert.doesNotMatch(css, /@import/);
});

test("only saved.js stores anything", () => {
  assert.deepEqual(using(/localStorage/), ["saved.js"]);
  assert.deepEqual(using(/sessionStorage|indexedDB|document\.cookie|caches\.|serviceWorker/), []);
});

test("only jellyfin.js talks to another server", () => {
  assert.deepEqual(using(/\bfetch\(/).sort(), ["app.js", "jellyfin.js", "worker.js"]);
  assert.deepEqual([...code["app.js"].matchAll(/\bfetch\(([^)]*)\)/g)].map((m) => m[1]), ['"example.json"']);
  assert.match(code["worker.js"], /fetch\(new URL\("\.\/fin_ale\.zip", import\.meta\.url\)\)/);
  assert.deepEqual(using(/XMLHttpRequest|WebSocket|EventSource|sendBeacon|RTCPeerConnection/), []);
});

test("nothing is logged, and server text never becomes HTML", () => {
  assert.deepEqual(using(/console\./), []);
  assert.deepEqual(using(/innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function/), []);
});

test("every element the code asks for exists", () => {
  const ids = new Set([...html.matchAll(/\bid="([^"]+)"/g)].map((m) => m[1]));
  for (const name of scripts) {
    for (const [, id] of code[name].matchAll(/\$\("([^"]+)"\)/g)) assert.ok(ids.has(id), `${name} uses #${id}`);
  }
});

test("the security policy", () => {
  const policies = {};
  let path;
  for (const line of read("_headers").split("\n")) {
    if (/^\//.test(line)) path = line.trim();
    const [, policy] = line.match(/^\s+Content-Security-Policy: (.*)/) ?? [];
    if (policy) policies[path] = Object.fromEntries(policy.split("; ").map((rule) => [rule.split(" ")[0], rule.split(" ").slice(1).join(" ")]));
  }
  assert.deepEqual(Object.keys(policies), ["/", "/index.html", "/worker.js"]);
  assert.deepEqual(policies["/"], policies["/index.html"]);
  const page = policies["/"], worker = policies["/worker.js"];
  assert.equal(page["default-src"], "'none'");
  assert.equal(page["script-src"], "'self'"); // so the page can't run Python, or inline code
  assert.equal(page["form-action"], "'none'");
  assert.equal(page["frame-ancestors"], "'none'");
  assert.equal(page["require-trusted-types-for"], "'script'");
  assert.equal(worker["default-src"], "'none'");
  assert.equal(worker["connect-src"], "'self'"); // the code that holds the key can't send it anywhere
});
