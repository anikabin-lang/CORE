// Interactive-ish exploration: login, open job, run a list of JS "actions" files, screenshot after.
import { login, BASE } from "./common.mjs";
import { sleep } from "./cdp.mjs";
const [user, path, out, actionsFile] = process.argv.slice(2);
const b = await login(user, process.env.CVAT_PW);
try {
  await b.goto(BASE + path);
  await b.waitFor("document.querySelector('#cvat_canvas_background')", 60000, "canvas");
  await sleep(3000);
  const mod = await import("./" + actionsFile);
  await mod.default(b);
  await b.shot(out);
} finally {
  await b.close();      // deletes the browser profile (session cookie) even when a step fails
}
