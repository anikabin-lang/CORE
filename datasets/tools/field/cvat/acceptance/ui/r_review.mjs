import { sleep } from "./cdp.mjs";
import { canvasXform, itemIdByLabel, setAttr } from "./draw.mjs";
const log = (...a) => console.log("[R]", ...a);
export default async (b) => {
  // 1. raise an issue on the brick region (Review workspace, issue tool: drag a box, type a comment, submit)
  await b.clickSel(".cvat-issue-control"); await sleep(600);
  const t = await canvasXform(b);
  const p1 = [t.x + 220 * t.s, t.y + 220 * t.s], p2 = [t.x + 420 * t.s, t.y + 380 * t.s];
  await b.mouse("mouseMoved", ...p1, { button: "none" }); await b.mouse("mousePressed", ...p1);
  for (let k = 1; k <= 10; k++) { await b.mouse("mouseMoved", p1[0] + (p2[0] - p1[0]) * k / 10, p1[1] + (p2[1] - p1[1]) * k / 10); await sleep(30); }
  await b.mouse("mouseReleased", ...p2); await sleep(1200);
  log("issue dialog:", (await b.eval("[...document.querySelectorAll('.cvat-create-issue-dialog, [class*=issue-dialog], .ant-popover:not(.ant-popover-hidden)')].map(e=>e.innerText).join(' ## ')")).split(String.fromCharCode(10)).join(" | "));
  const ta = await b.rect(".cvat-create-issue-dialog textarea, .cvat-create-issue-dialog input");
  if (ta) {
    await b.click(ta.x, ta.y); await b.type("Brick is not occluded; occlusion should be none (guide 6.4)");
    await b.clickSel(".cvat-create-issue-dialog .ant-btn-primary"); await sleep(1500);
  }
  log("issues listed:", await b.eval("document.querySelectorAll('.cvat-objects-sidebar-issue-item, [class*=issue-item]').length"));
  // 2. correct attributes in the Standard workspace
  await b.clickSel(".cvat-workspace-selector .ant-select-selector"); await sleep(500);
  await b.clickSel(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option", "Standard"); await sleep(2500);
  const brick = await itemIdByLabel(b, "masonry_brick"); await setAttr(b, brick, "occlusion", "none");
  const conc = await itemIdByLabel(b, "concrete"); await setAttr(b, conc, "label_confidence", "confident");
  log("corrected brick", brick, "concrete", conc);
  await b.clickSel(".cvat-annotation-header-save-button"); await sleep(2500);
  // 3. complete the review
  await b.clickSel(".cvat-annotation-header-menu-button"); await sleep(800);
  log("menu:", await b.eval("[...document.querySelectorAll('.ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item, .ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-submenu-title')].map(e=>e.innerText.trim()).join(' | ')"));
  await b.clickSel(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-submenu-title, .ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", "Change job state"); await sleep(900);
  await b.clickSel(".ant-dropdown-menu-item", "completed"); await sleep(1200);
  const ok = await b.rect(".ant-modal .ant-btn-primary"); if (ok) { await b.click(ok.x, ok.y); await sleep(1500); }
  log("review job set to completed");
};
