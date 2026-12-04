import { sleep } from "./cdp.mjs";
export async function canvasXform(b) {
  return b.eval("(()=>{const c=document.querySelector('#cvat_canvas_background');const r=c.getBoundingClientRect();return {x:r.x,y:r.y,s:r.width/c.width}})()");
}
export async function pickLabel(b, label) {
  await b.clickSel(".cvat-draw-shape-popover .ant-select-selector");
  await sleep(300); await b.type(label); await sleep(400);
  await b.clickSel(".ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option", label);
  await sleep(300);
}
export async function drawPolygon(b, label, pts) {
  await b.clickSel(".cvat-draw-polygon-control"); await sleep(600);
  await pickLabel(b, label);
  const chosen = await b.eval("document.querySelector('.cvat-draw-shape-popover .ant-select-selection-item')?.innerText");
  if (chosen !== label) throw new Error(`label selector shows ${chosen}, wanted ${label}`);
  await b.clickSel(".cvat-draw-polygon-shape-button"); await sleep(500);
  const t = await canvasXform(b);
  let last = null;
  for (const [X, Y] of pts) {
    const x = t.x + X * t.s, y = t.y + Y * t.s;
    if (last) for (let k = 1; k <= 8; k++) { await b.mouse("mouseMoved", last[0] + (x - last[0]) * k / 8, last[1] + (y - last[1]) * k / 8, { button: "none" }); await sleep(25); }
    await b.click(x, y); await sleep(450); last = [x, y];
  }
  await b.key("n", { code: "KeyN", keyCode: 78 });
  await sleep(800);
}

const S = (s) => JSON.stringify(s);
// newest sidebar item (highest client id) or a specific one
export async function newestItemId(b) {
  return b.eval("Math.max(...[...document.querySelectorAll('.cvat-objects-sidebar-state-item')].map(e=>Number(e.id.split('-').pop())))");
}
export async function expand(b, id) {
  const open = await b.eval(`!!document.querySelector('#cvat-objects-sidebar-state-item-${id} .ant-collapse-item-active')`);
  if (!open) { await scrollTo(b, `#cvat-objects-sidebar-state-item-${id} .ant-collapse-header`); await b.clickSel(`#cvat-objects-sidebar-state-item-${id} .ant-collapse-header`); await sleep(600); }
}
async function scrollTo(b, sel) { await b.eval(`document.querySelector(${S(sel)})?.scrollIntoView({block:'center'})`); await sleep(250); }
export async function wrapperSel(b, id, name) {
  const idx = await b.eval(`[...document.querySelectorAll('#cvat-objects-sidebar-state-item-${id} .cvat-object-item-attribute-wrapper')].findIndex(w => (w.innerText||'').split(String.fromCharCode(10))[0].trim() === ${S(name)})`);
  if (idx < 0) throw new Error(`attribute ${name} not found on item ${id}`);
  return `#cvat-objects-sidebar-state-item-${id} .cvat-object-item-attribute-wrapper:nth-of-type(${idx + 1})`;
}
export async function setAttr(b, id, name, value) {
  await expand(b, id);
  const idx = await b.eval(`[...document.querySelectorAll('#cvat-objects-sidebar-state-item-${id} .cvat-object-item-attribute-wrapper')].findIndex(w => (w.innerText||'').split(String.fromCharCode(10))[0].trim() === ${S(name)})`);
  if (idx < 0) throw new Error(`attribute ${name} not found on item ${id}`);
  const W = `[...document.querySelectorAll('#cvat-objects-sidebar-state-item-${id} .cvat-object-item-attribute-wrapper')][${idx}]`;
  await b.eval(`${W}.scrollIntoView({block:'center'})`); await sleep(250);
  if (process.env.UI_DEBUG) console.log('setAttr', id, name, value, 'idx', idx, 'expanded', await b.eval(`!!document.querySelector('#cvat-objects-sidebar-state-item-${id} .ant-collapse-item-active')`));
  const kind = await b.eval(`${W}.querySelector('.ant-select') ? 'select' : ${W}.querySelector('.ant-checkbox') ? 'checkbox' : 'text'`);
  const box = async (inner) => b.eval(`(()=>{const e=${W}.querySelector(${S(inner)});const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()`);
  if (kind === "select") {
    const c = await box(".ant-select-selector"); await b.click(c.x, c.y); await sleep(500);
    for (let i = 0; i < 40; i++) {
      const active = await b.eval("document.querySelector('.ant-select-dropdown:not(.ant-select-dropdown-hidden) .ant-select-item-option-active')?.getAttribute('title')");
      if (active === value) { await b.key("Enter", { code: "Enter", keyCode: 13 }); break; }
      await b.key("ArrowDown", { code: "ArrowDown", keyCode: 40 });
    }
  } else if (kind === "checkbox") {
    const checked = await b.eval(`${W}.querySelector('input[type=checkbox]').checked`);
    if (checked !== (value === "true")) { const c = await box(".ant-checkbox"); await b.click(c.x, c.y); }
  } else {
    const c = await box(".cvat-object-item-text-attribute"); await b.click(c.x, c.y);
    await b.key("a", { code: "KeyA", keyCode: 65, modifiers: 2 }); await b.type(value); await b.key("Tab", { code: "Tab", keyCode: 9 });
  }
  await sleep(400);
  if (process.env.UI_DEBUG) console.log('  after', kind, 'wrappers', await b.eval(`document.querySelectorAll('#cvat-objects-sidebar-state-item-${id} .cvat-object-item-attribute-wrapper').length`));
  const shown = await b.eval(`(()=>{const w=${W};const s=w.querySelector('.ant-select-selection-item');if(s)return s.getAttribute('title')||s.innerText;const c=w.querySelector('input[type=checkbox]');if(c)return String(c.checked);return w.querySelector('.cvat-object-item-text-attribute').value})()`);
  if (shown !== value) throw new Error(`attribute ${name} on ${id}: UI shows ${shown}, wanted ${value}`);
}
export async function toForeground(b, id) {
  await scrollTo(b, `#cvat-objects-sidebar-state-item-${id} .cvat-object-item-menu-button`);
  const r = await b.eval(`(()=>{const q=document.querySelector('#cvat-objects-sidebar-state-item-${id} .cvat-object-item-menu-button').getBoundingClientRect();return {x:q.x+q.width/2,y:q.y+q.height/2}})()`);
  await b.click(r.x, r.y);
  await b.waitFor("[...document.querySelectorAll('.ant-dropdown-menu-item')].some(e=>e.innerText.trim()==='To foreground' && e.getClientRects().length)", 8000, "object menu");
  await sleep(700);                                     // let the dropdown finish its opening animation
  await b.clickSel(".ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item", "To foreground"); await sleep(600);
}

export async function itemIdByLabel(b, label) {
  return b.eval(`[...document.querySelectorAll('.cvat-objects-sidebar-state-item')].filter(e=>e.querySelector('.cvat-objects-sidebar-state-item-label-selector')?.innerText.trim()===${JSON.stringify(label)}).map(e=>Number(e.id.split('-').pop()))[0]`);
}
