// What a browser will do with a server address, worked out before anything is sent.
// The rules come from the tests in docs/hosted-plan.md, section 5.1.

export function readAddress(text) {
  let url;
  try { url = new URL(text.trim()); } catch { return null; }
  if (!["http:", "https:"].includes(url.protocol) || !url.hostname) return null;
  return { url, host: url.host, secure: url.protocol === "https:", place: place(url.hostname) };
}

// "this computer", "home" (a private address or name), "ip" (a public address) or "name".
function place(hostname) {
  const host = hostname.replace(/^\[|\]$/g, "").toLowerCase();
  const v4 = host.match(/^(\d+)\.(\d+)\.\d+\.\d+$/);
  if (v4) {
    const [a, b] = [Number(v4[1]), Number(v4[2])];
    if (a === 127) return "this computer";
    const home = a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168)
      || (a === 169 && b === 254) || (a === 100 && b >= 64 && b <= 127);
    return home ? "home" : "ip";
  }
  if (host.includes(":")) {
    if (host === "::1") return "this computer";
    return /^(f[cd]|fe[89ab])/.test(host) ? "home" : "ip";
  }
  if (host === "localhost" || host.endsWith(".localhost")) return "this computer";
  if (!host.includes(".") || /\.(local|lan|home|internal|home\.arpa)$/.test(host)) return "home";
  return "name";
}

const isIp = (host) => /^\[|^\d+\.\d+\.\d+\.\d+$/.test(host);

// engine: "webkit" (Safari, and every browser on iPhone and iPad), "firefox" or "chromium".
export function readBrowser(nav = navigator, page = location) {
  const ua = nav.userAgent;
  // iPads call themselves Macs, but no Mac has a touch screen.
  const ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && nav.maxTouchPoints > 1);
  const engine = ios || (/Safari\//.test(ua) && !/Chrom(e|ium)\/|Edg\/|Android/.test(ua)) ? "webkit"
    : /Firefox\//.test(ua) ? "firefox" : "chromium";
  return { ios, engine, hosted: page.protocol === "https:" };
}

// Advice to show under the address box, or null when it should simply work.
// level "stop" means this is known not to work; "warn" means it might not, or is unsafe.
export function advise(address, browser) {
  const { secure, place: where, url } = address;
  if (secure) {
    return isIp(url.hostname) ? {
      level: "warn", title: "This address probably won't connect",
      text: "Secure certificates are made for names, not numbers. Use your server's https:// name, "
        + "or try http:// if you're on a computer at home.",
    } : null;
  }
  if (where === "this computer") return null;
  if (browser.hosted && browser.engine === "webkit") {
    return {
      level: "stop", help: true,
      title: browser.ios ? "iPhones and iPads block this address" : "Safari blocks this address",
      text: "It starts with http://, and this browser won't let a website use that. Use an https:// "
        + "address, or open Fin-ale in Chrome, Edge or Brave on a computer.",
    };
  }
  if (where === "home") {
    if (!browser.hosted) return null;
    return browser.engine === "firefox" ? {
      level: "warn", help: true, title: "Firefox may block this address",
      text: "If Firefox asks to let this site reach your local network, choose Allow. If it still "
        + "doesn't connect, use Chrome, Edge or Brave on a computer, or an https:// address.",
    } : {
      level: "info", title: "Your browser will ask for permission",
      text: "It may ask to let this site reach devices on your local network. Choose Allow, so it can "
        + "talk to your server. You need to be on the same network as the server.",
    };
  }
  if (browser.hosted) {
    return {
      level: "warn", help: true, title: "Browsers usually block this address",
      text: "It starts with http:// and isn't on your home network. Use its https:// address, or its "
        + "home network address if you're at home.",
    };
  }
  return {
    level: "warn", title: "Your key could be read on the way",
    text: "This address starts with http:// and goes over the internet, where nothing protects the "
      + "key. Use https:// if your server has it.",
  };
}
