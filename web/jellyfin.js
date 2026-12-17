// Every request to the visitor's server is made here. GET only, no cookies, no redirects.

const TIMEOUT = 60_000;
const MOST_BYTES = 50_000_000;
const localNetworkOption = "targetAddressSpace" in Request.prototype;

let stop = new AbortController();
const needsLocal = new Set(); // servers that only answered a local network request

export function cancelRequests() {
  stop.abort();
  stop = new AbortController();
}

export async function request(url, headers = {}) {
  const { origin } = new URL(url);
  let reply = await send(url, headers, needsLocal.has(origin));
  // A plain http:// name on a secure page is blocked unless the request says it is local.
  if (reply.error === "TypeError" && localNetworkOption && !needsLocal.has(origin)
      && url.startsWith("http:") && location.protocol === "https:") {
    reply = await send(url, headers, true);
    if (!reply.error) needsLocal.add(origin);
  }
  return reply;
}

async function send(url, headers, local) {
  const options = {
    method: "GET", headers, credentials: "omit", redirect: "manual", cache: "no-store",
    referrerPolicy: "no-referrer",
    signal: AbortSignal.any([stop.signal, AbortSignal.timeout(TIMEOUT)]),
  };
  if (local) options.targetAddressSpace = "local";
  try {
    const response = await fetch(url, options);
    if (response.type === "opaqueredirect") return { status: 302, body: new Uint8Array(), error: null };
    return { status: response.status, body: await read(response), error: null,
      type: response.headers.get("Content-Type") };
  } catch (err) {
    return { status: 0, body: null, error: err.name || "Error" };
  }
}

async function read(response) {
  const parts = [];
  let size = 0;
  for (const reader = response.body?.getReader(); reader;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > MOST_BYTES) {
      reader.cancel();
      throw Object.assign(new Error(), { name: "TooMuchData" });
    }
    parts.push(value);
  }
  const body = new Uint8Array(size);
  let at = 0;
  for (const part of parts) { body.set(part, at); at += part.length; }
  return body;
}

// Artwork needs no key, so none is sent. Anything missing is left out.
export async function loadArt(base, ids) {
  const art = new Map();
  const queue = [...new Set(ids)].filter((id) => /^[0-9a-f]{32}$/.test(id));
  const work = async () => {
    for (let id; (id = queue.shift());) {
      const reply = await request(`${base}/Items/${id}/Images/Primary?maxHeight=900&quality=85`);
      if (reply.status !== 200) continue;
      try {
        art.set(id, await createImageBitmap(new Blob([reply.body], { type: reply.type ?? "" })));
      } catch { /* not a picture */ }
    }
  };
  await Promise.all([work(), work(), work(), work()]);
  return art;
}
