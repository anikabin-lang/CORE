import { sleep } from "./cdp.mjs";
import { drawPolygon, newestItemId, setAttr, toForeground, itemIdByLabel } from "./draw.mjs";
const log = (...a) => console.log("[ADJ]", ...a);
export default async (b) => {
  log("seeded items:", await b.eval("document.querySelectorAll('.cvat-objects-sidebar-state-item').length"));
  await drawPolygon(b, "unknown", [[955, 605], [1145, 605], [1145, 795], [955, 795]]);
  const id = await newestItemId(b);
  for (const [k, v] of Object.entries({ reason: "unfamiliar", best_guess: "glass", hz_other_hazard_suspect: "true" })) await setAttr(b, id, k, v);
  await toForeground(b, id);
  const tag = await itemIdByLabel(b, "image_level");
  await setAttr(b, tag, "segmentation_status", "complete");
  await setAttr(b, tag, "extra_materials_present", "");
  log("added unknown", id, "; tag", tag, "updated");
  await b.clickSel(".cvat-annotation-header-save-button"); await sleep(2500);
  await b.clickSel(".cvat-annotation-header-menu-button"); await sleep(800);
  await b.clickSel(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-submenu-title, .ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", "Change job state"); await sleep(900);
  await b.clickSel(".ant-dropdown-menu-item", "completed"); await sleep(1200);
  const ok = await b.rect(".ant-modal .ant-btn-primary"); if (ok) { await b.click(ok.x, ok.y); await sleep(1500); }
  log("adjudication job completed");
};
