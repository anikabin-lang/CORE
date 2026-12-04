// Minimal Chrome DevTools Protocol driver (Node 24 built-ins only: WebSocket, fetch). SYNTHETIC acceptance test only.
// Real input events: Input.dispatchMouseEvent / Input.dispatchKeyEvent / Input.insertText into the live CVAT page.
// Every network request the page makes is recorded (requests[]) for the privacy audit.
import { spawn } from "node:child_process";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function launch({ port = 9333, width = 1600, height = 1000 } = {}) {
  const profile = mkdtempSync(join(tmpdir(), "core-cvat-ui-"));
  const proc = spawn(CHROME, [
    "--headless=new", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, `--window-size=${width},${height}`,
    "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-background-networking",
    "--disable-component-update", "--disable-sync", "--disable-default-apps", "--no-pings", "--metrics-recording-only",
    "--disable-features=OptimizationHints,MediaRouter,Translate", "about:blank"], { stdio: "ignore" });
  let targets;
  for (let i = 0; i < 60; i++) {
    try { targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json(); if (targets.length) break; } catch {}
    await sleep(250);
  }
  const page = targets.find((t) => t.type === "page");
  const b = new Browser(page.webSocketDebuggerUrl, proc, profile);
  await b.open();
  await b.send("Page.enable"); await b.send("Runtime.enable"); await b.send("Network.enable");
  await b.send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile: false });
  return b;
}

class Browser {
  constructor(url, proc, profile) { this.url = url; this.proc = proc; this.profile = profile; this.id = 0; this.pending = new Map(); this.requests = []; this.console = []; }
  open() {
    return new Promise((res) => {
      this.ws = new WebSocket(this.url);
      this.ws.onopen = () => res();
      this.ws.onmessage = (ev) => {
        const m = JSON.parse(ev.data);
        if (m.id && this.pending.has(m.id)) { const { resolve, reject } = this.pending.get(m.id); this.pending.delete(m.id); m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result); }
        else if (m.method === "Network.requestWillBeSent") this.requests.push({ url: m.params.request.url, method: m.params.request.method });
        else if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") this.console.push(m.params.args.map((a) => a.value ?? a.description).join(" "));
      };
    });
  }
  send(method, params = {}) { const id = ++this.id; this.ws.send(JSON.stringify({ id, method, params })); return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject })); }
  async eval(expr) {
    const r = await this.send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error("eval: " + JSON.stringify(r.exceptionDetails).slice(0, 400));
    return r.result.value;
  }
  async goto(url) { await this.send("Page.navigate", { url }); await sleep(1500); }
  async waitFor(expr, timeout = 30000, what = expr) {
    const t0 = Date.now();
    while (Date.now() - t0 < timeout) { try { const v = await this.eval(expr); if (v) return v; } catch {} await sleep(300); }
    throw new Error("timeout waiting for " + what);
  }
  async rect(selector, text = null, index = 0) {
    return this.eval(`(() => { let els = [...document.querySelectorAll(${JSON.stringify(selector)})].filter(e => e.offsetParent !== null || e.getClientRects().length);
      ${text !== null ? `els = els.filter(e => (e.innerText || e.value || '').trim() === ${JSON.stringify(text)});` : ""}
      const e = els[${index}]; if (!e) return null; const r = e.getBoundingClientRect(); return {x: r.x + r.width/2, y: r.y + r.height/2, w: r.width, h: r.height}; })()`);
  }
  async mouse(type, x, y, extra = {}) { await this.send("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1, ...extra }); }
  async click(x, y, { double = false } = {}) {
    await this.mouse("mouseMoved", x, y, { button: "none" }); await sleep(60);
    await this.mouse("mousePressed", x, y); await sleep(40); await this.mouse("mouseReleased", x, y); await sleep(120);
    if (double) { await this.mouse("mousePressed", x, y, { clickCount: 2 }); await this.mouse("mouseReleased", x, y, { clickCount: 2 }); await sleep(120); }
  }
  async clickSel(selector, text = null, index = 0, timeout = 15000) {
    const t0 = Date.now(); let box = null;
    while (!box && Date.now() - t0 < timeout) { box = await this.rect(selector, text, index); if (!box) await sleep(250); }
    if (!box) throw new Error(`not found: ${selector} ${text ?? ""}`);
    await this.click(box.x, box.y); return box;
  }
  async key(key, { code = key, keyCode = 0, modifiers = 0, text } = {}) {
    await this.send("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: keyCode, modifiers, ...(text ? { text } : {}) });
    await this.send("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: keyCode, modifiers }); await sleep(120);
  }
  async type(text) { await this.send("Input.insertText", { text }); await sleep(100); }
  async shot(path) { const r = await this.send("Page.captureScreenshot", { format: "png" }); writeFileSync(path, Buffer.from(r.data, "base64")); }
  // The profile holds the session cookie / token of whoever logged in: always delete it.
  async close() { try { await this.send("Browser.close"); } catch {} this.proc.kill(); await sleep(1500); try { rmSync(this.profile, { recursive: true, force: true }); } catch {} }
}
export { sleep };
