// Coordinator: native UI export of a job ("CVAT for images 1.1", Save images OFF) and download via the UI.
// usage (via run_ui.py core-admin step.mjs /tasks/T/jobs/J out.png export_ui.mjs) with EXPORT_DIR env.
import { sleep } from "./cdp.mjs";
import { readdirSync, statSync } from "node:fs";
export default async (b) => {
  const dir = process.env.EXPORT_DIR;
  await b.send("Browser.setDownloadBehavior", { behavior: "allow", downloadPath: dir, eventsEnabled: true });
  const before = new Set(readdirSync(dir));
  await b.clickSel(".cvat-annotation-header-menu-button"); await sleep(800);
  await b.clickSel(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", "Export job dataset"); await sleep(1200);
  const fmt = await b.eval("document.querySelector('.cvat-modal-export-select .ant-select-selection-item')?.innerText");
  const saveImages = await b.eval("document.querySelector('.cvat-modal-export-save-images')?.getAttribute('aria-checked')");
  console.log("[export] format:", fmt, "| save images:", saveImages);
  if (fmt !== "CVAT for images 1.1" || saveImages !== "false") throw new Error("unexpected export settings");
  await b.clickSel(".ant-modal .ant-btn-primary", "OK"); await sleep(3000);
  console.log("[export] notifications:", (await b.eval("[...document.querySelectorAll('.ant-notification-notice')].map(n=>n.innerText).join(' ## ')")).split("\n").join(" | "));
  // Notification: "check progress and download the file here" -> Requests page; newest card first.
  await b.goto("http://localhost:8080/requests");
  await b.waitFor("(document.querySelector('.cvat-requests-card')?.innerText||'').includes('Finished')", 90000, "finished request");
  console.log("[export] request card:", (await b.eval("document.querySelector('.cvat-requests-card').innerText")).split(String.fromCharCode(10)).join(" | "));
  const r = await b.eval("(()=>{const q=document.querySelector('.cvat-requests-card .cvat-requests-page-actions-button').getBoundingClientRect();return {x:q.x+q.width/2,y:q.y+q.height/2}})()");
  await b.click(r.x, r.y); await sleep(800);
  await b.clickSel(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", "Download");
  for (let i = 0; i < 60; i++) {
    const now = readdirSync(dir).filter(f => !before.has(f) && !f.endsWith(".crdownload"));
    if (now.length) { console.log("[export] downloaded:", now.map(f => `${f} (${statSync(dir + "/" + f).size} B)`)); return; }
    await sleep(1000);
  }
  await b.shot(dir + "/../export-debug.png");
  throw new Error("no download; see export-debug.png");
};
