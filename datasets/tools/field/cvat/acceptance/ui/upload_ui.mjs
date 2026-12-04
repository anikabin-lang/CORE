// Coordinator: Menu -> Upload annotations -> format "CVAT 1.1" -> file -> OK (UI), into the ADJUDICATION job only.
import { sleep } from "./cdp.mjs";
export default async (b) => {
  await b.clickSel(".cvat-annotation-header-menu-button"); await sleep(800);
  await b.clickSel(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", "Upload annotations"); await sleep(1200);
  console.log("[U] modal:", (await b.eval("document.querySelector('.ant-modal')?.innerText||'none'")).split(String.fromCharCode(10)).join(" | "));
  // choose format
  await b.clickSel(".ant-modal .ant-select-selector"); await sleep(500);
  await b.type("CVAT 1.1"); await sleep(500);
  await b.clickSel(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option", "CVAT 1.1"); await sleep(500);
  // attach the file to the dialog's file input
  const doc = await b.send("DOM.getDocument", { depth: -1 });
  const { nodeId } = await b.send("DOM.querySelector", { nodeId: doc.root.nodeId, selector: ".ant-modal input[type=file]" });
  await b.send("DOM.setFileInputFiles", { nodeId, files: [process.env.SEED] }); await sleep(800);
  console.log("[U] file shown:", await b.eval("document.querySelector('.ant-modal .ant-upload-list')?.innerText || 'none'"));
  await b.clickSel(".ant-modal .ant-btn-primary"); await sleep(1500);
  const confirm = await b.rect(".ant-modal-confirm .ant-btn-primary, .ant-modal-confirm-btns .ant-btn-primary");
  if (confirm) { console.log("[U] confirm:", (await b.eval("document.querySelector('.ant-modal-confirm')?.innerText")).split(String.fromCharCode(10)).join(" | ")); await b.click(confirm.x, confirm.y); }
  await sleep(8000);
  console.log("[U] notifications:", (await b.eval("[...document.querySelectorAll('.ant-notification-notice')].map(n=>n.innerText).join(' ## ')")).split(String.fromCharCode(10)).join(" | "));
};
