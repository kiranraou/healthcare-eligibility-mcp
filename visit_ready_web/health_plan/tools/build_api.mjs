// Writes api/benefits.json from plan-data.js: the plan's public benefit API, a static
// file any site can fetch. Run from the health_plan folder: node tools/build_api.mjs
import { mkdir, writeFile } from "node:fs/promises";
import { PlanData } from "../plan-data.js";

const out = new URL("../api/benefits.json", import.meta.url);
await mkdir(new URL("../api/", import.meta.url), {recursive: true});
await writeFile(out, JSON.stringify(PlanData.benefits(), null, 2) + "\n");
console.log("wrote", out.pathname);
