import { launch, sleep } from "./cdp.mjs";
export const BASE = "http://localhost:8080";
export async function login(user, pw) {
  const b = await launch();
  await b.goto(`${BASE}/auth/login`);
  await b.waitFor("document.querySelectorAll('input').length >= 1", 30000, "login input");
  await sleep(500);
  await b.clickSel("input"); await b.type(user);
  await b.waitFor("document.querySelectorAll('input[type=password]').length >= 1", 15000, "password field");
  await b.clickSel("input[type=password]"); await b.type(pw);
  await b.key("Enter", { code: "Enter", keyCode: 13, text: "\r" });
  await b.waitFor("!location.pathname.startsWith('/auth')", 30000, "post-login redirect");
  await sleep(1500);
  return b;
}
export function nonLocal(b) { return [...new Set(b.requests.map(r => r.url).filter(u => !/^(https?:\/\/(localhost|127\.0\.0\.1)[:/]|data:|blob:|about:|chrome)/.test(u)).map(u => new URL(u).host))]; }
