// Annotator A corrects the layer of the AAC block (it was sent to the background by mistake), saves, completes the job.
import { sleep } from "./cdp.mjs";
import { itemIdByLabel, toForeground } from "./draw.mjs";
export default async (b) => {
  const id = await itemIdByLabel(b, "masonry_block_other");
  console.log("[A] AAC item", id);
  await toForeground(b, id);
  await b.clickSel(".cvat-annotation-header-save-button"); await sleep(2500);
  await b.clickSel(".cvat-annotation-header-menu-button"); await sleep(800);
  await b.clickSel(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-submenu-title, .ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", "Change job state"); await sleep(900);
  console.log("[A] state options:", await b.eval("[...document.querySelectorAll('.ant-dropdown-menu-submenu-popup:not(.ant-dropdown-menu-submenu-hidden) .ant-dropdown-menu-item, .ant-dropdown-menu-sub .ant-dropdown-menu-item')].map(e=>e.innerText.trim()).join(' | ')"));
  await b.clickSel(".ant-dropdown-menu-item", "completed"); await sleep(1500);
  console.log("[A] modal:", (await b.eval("document.querySelector('.ant-modal-confirm, .ant-modal')?.innerText || 'none'")).split(String.fromCharCode(10)).join(" | "));
  const ok = await b.rect(".ant-modal .ant-btn-primary");
  if (ok) { await b.click(ok.x, ok.y); await sleep(1500); }
};
