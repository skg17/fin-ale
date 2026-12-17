// Run with: node --test "tests/web/*.test.js"
import assert from "node:assert/strict";
import test from "node:test";
import { advise, readAddress, readBrowser } from "../../web/address.js";

const at = (text) => readAddress(text);
const level = (text, engine, hosted = true, ios = false) => advise(at(text), { engine, hosted, ios })?.level ?? null;

test("where an address is", () => {
  const places = { "http://192.168.1.20:8096": "home", "http://10.0.0.2": "home", "http://172.32.0.1": "ip",
    "http://100.101.1.1": "home", "http://jellyfin.local:8096": "home", "http://nas:8096": "home",
    "https://media.example.com/jellyfin": "name", "http://localhost:8096": "this computer",
    "http://[::1]:8096": "this computer", "http://[fd00::1]": "home", "http://[2001:db8::1]": "ip" };
  for (const [text, place] of Object.entries(places)) assert.equal(at(text).place, place, text);
  for (const bad of ["", "jellyfin", "192.168.1.20:8096", "ftp://x", "javascript:alert(1)"]) assert.equal(at(bad), null, bad);
});

test("the edges of the private ranges, and names dressed up as them", () => {
  const places = { "http://172.15.0.1": "ip", "http://172.16.0.1": "home", "http://172.31.255.255": "home",
    "http://100.63.0.1": "ip", "http://100.64.0.1": "home", "http://100.128.0.1": "ip", "http://192.169.0.1": "ip",
    "http://169.254.1.1": "home", "http://11.0.0.1": "ip", "http://127.9.9.9": "this computer",
    "http://[fe80::1]": "home", "http://server.home.arpa": "home", "http://app.localhost": "this computer",
    "http://2130706433": "this computer", // 127.0.0.1 as one number
    "http://192.168.1.20.example.com": "name", "http://local.example.com": "name", "http://notlocal": "home" };
  for (const [text, place] of Object.entries(places)) assert.equal(at(text).place, place, text);
  assert.equal(at("https://good.example@other.example/").host, "other.example"); // the host that would get the key
});

test("what was found in the browser tests", () => {
  assert.equal(level("http://192.168.1.20:8096", "webkit"), "stop");
  assert.equal(level("http://192.168.1.20:8096", "chromium"), "info");
  assert.equal(level("http://192.168.1.20:8096", "firefox"), "warn");
  assert.equal(level("https://media.example.com", "webkit"), null);
  assert.equal(level("https://box.tail1.ts.net", "webkit"), null);
  assert.equal(level("https://192.168.1.20", "webkit"), "warn");
  assert.equal(level("http://192.168.1.20:8096", "webkit", false), null); // from this computer
});

test("a key sent in the open is warned about", () => {
  assert.equal(level("http://media.example.com", "chromium", false), "warn");
  assert.equal(level("http://media.example.com", "chromium", true), "warn");
});

test("telling browsers apart", () => {
  const page = { protocol: "https:" }, mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/";
  const read = (userAgent, maxTouchPoints = 0) => readBrowser({ userAgent, maxTouchPoints }, page);
  assert.equal(read(mac + "605.1.15 (KHTML, like Gecko) Version/27.2 Safari/605.1.15").engine, "webkit");
  assert.equal(read(mac + "605.1.15 (KHTML, like Gecko) Version/27.2 Safari/605.1.15").ios, false);
  assert.equal(read(mac + "605.1.15 (KHTML, like Gecko) Version/27.2 Safari/605.1.15", 5).ios, true); // iPad
  assert.equal(read("Mozilla/5.0 (iPhone; CPU iPhone OS 18_7) AppleWebKit/605.1.15 CriOS/140 Mobile Safari/604.1").engine, "webkit");
  assert.equal(read(mac + "537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36").engine, "chromium");
  assert.equal(read("Mozilla/5.0 (X11; Linux x86_64; rv:150.0) Gecko/20100101 Firefox/150.0").engine, "firefox");
});
