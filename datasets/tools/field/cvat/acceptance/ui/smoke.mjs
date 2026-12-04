// Login smoke test:  python run_ui.py core-admin smoke.mjs
import { login } from "./common.mjs";
const b = await login(process.argv[2], process.env.CVAT_PW);
try { console.log("[SMOKE] signed in, url:", await b.eval("location.href")); } finally { await b.close(); }
