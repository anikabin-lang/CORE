const WORK = process.env.CORE_CVAT_ACCEPT_DIR || "C:/core-data/tools/cvat/acceptance";
// Annotator B: what can B see? Visible jobs; direct URL to A's job; API calls with B's own session cookie.
import { sleep } from "./cdp.mjs";
export default async (b) => {
  await b.goto("http://localhost:8080/jobs"); await sleep(4000);
  console.log("[A] jobs page:", (await b.eval("document.querySelector('.cvat-jobs-page, main, #root').innerText")).split(String.fromCharCode(10)).filter(x=>/Job #|job|assignee|No /i.test(x)).slice(0,8).join(" | "));
  await b.goto("http://localhost:8080/tasks/7/jobs/7"); await sleep(6000);
  console.log("[A] A's job URL ->", (await b.eval("document.body.innerText")).split(String.fromCharCode(10)).filter(x=>x.trim()).slice(-6).join(" | "));
  await b.shot(`${WORK}/evidence/ui/21-A-opens-B-job.png`);
  const api = await b.eval(`(async()=>{const o={headers:{Accept:'application/vnd.cvat+json','X-Organization':'core-acceptance'}};const r={};
    for (const u of ['/api/jobs/7','/api/jobs/7/annotations','/api/tasks/7','/api/tasks/7/annotations','/api/jobs/6','/api/jobs']) { const x=await fetch(u,o); r[u]=x.status+(u==='/api/jobs'?' count='+(await x.json()).count:''); }
    return JSON.stringify(r)})()`);
  console.log("[A] API with B's session:", api);
};
