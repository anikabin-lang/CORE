const WORK = process.env.CORE_CVAT_ACCEPT_DIR || "C:/core-data/tools/cvat/acceptance";
// Annotator A: full annotation of job (both frames) through the CVAT UI, per expected.mjs. Saves, then completes the job.
import { sleep } from "./cdp.mjs";
import { drawPolygon, newestItemId, setAttr, toForeground, canvasXform } from "./draw.mjs";
import { readFileSync } from "node:fs";
const EXPECTED = JSON.parse(readFileSync(process.env.PLAN, "utf8"));
const log = (...a) => console.log(`[${process.env.WHO || "?"}]`, ...a);
async function frameName(b) { return b.eval("document.querySelector('.cvat-player-filename-wrapper')?.innerText || document.querySelector('[class*=filename]')?.innerText"); }
async function save(b) {
  await b.clickSel(".cvat-annotation-header-save-button"); await sleep(2500);
}
export default async (b) => {
  const nFrames = Object.keys(EXPECTED).length;
  for (let f = 0; f < nFrames; f++) {
    const name = (await frameName(b)).split("/").pop().trim();
    const plan = EXPECTED[name]; if (!plan) throw new Error("unexpected frame " + name);
    log("frame", f, name);
    for (const s of plan.shapes) {
      await drawPolygon(b, s.label, s.pts);
      const id = await newestItemId(b);
      for (const [k, v] of Object.entries(s.attrs)) await setAttr(b, id, k, v);
      if (s.front) await toForeground(b, id);
      log("  drew", s.label, "id", id, "attrs", Object.keys(s.attrs).length, s.front ? "-> foreground" : "");
    }
    const grouped = plan.shapes.filter(s => s.group);
    if (grouped.length) {
      const t = await canvasXform(b);
      await b.key("g", { code: "KeyG", keyCode: 71 }); await sleep(500);
      for (const s of grouped) { const cx = (s.pts[0][0] + s.pts[2][0]) / 2, cy = (s.pts[0][1] + s.pts[2][1]) / 2; await b.click(t.x + cx * t.s, t.y + cy * t.s); await sleep(400); }
      await b.key("g", { code: "KeyG", keyCode: 71 }); await sleep(800);
      log("  grouped", grouped.length, "shapes");
    }
    await b.clickSel(".cvat-setup-tag-control"); await sleep(600);
    await b.clickSel(".cvat-add-tag-button"); await sleep(900);
    const tid = await newestItemId(b);
    for (const [k, v] of Object.entries(plan.tag)) await setAttr(b, tid, k, v);
    log("  tag", tid, JSON.stringify(plan.tag));
    await save(b);
    await b.shot(`${WORK}/evidence/ui/10-${process.env.WHO}-frame${f}.png`);
    if (f < nFrames - 1) { await b.clickSel(".cvat-player-next-button"); await sleep(3000); }
  }
  // complete the job (Menu -> Change job state -> completed -> Continue)
  await b.clickSel(".cvat-annotation-header-menu-button"); await sleep(800);
  await b.clickSel(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-submenu-title, .ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", "Change job state"); await sleep(900);
  await b.clickSel(".ant-dropdown-menu-item", "completed"); await sleep(1200);
  const ok = await b.rect(".ant-modal .ant-btn-primary"); if (ok) { await b.click(ok.x, ok.y); await sleep(1500); }
  log("job set to completed");
};
