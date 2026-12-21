// Point the clinic's agent at a published copy of the health plan's network, then rebuild.
//
// Usage, from the visit_ready_web folder:
//   node tools/set_partner_url.mjs <health plan network URL> --skill <agentify-website skill folder>
// Example:
//   node tools/set_partner_url.mjs https://you.github.io/repo/health_plan/maple_care_health_plan \
//        --skill ../agentic-web/skills/agentify-website
//
// It changes clinic/visit_ready_clinic.hocon (tools, link_labels and the instruction that
// names the partner tool) and allowed_peers in clinic/agent-manifest.json, then runs the
// skill's build, which writes the generated files. It never edits generated files itself.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

const args = process.argv.slice(2);
const url = args[0];
const skill = args[args.indexOf("--skill") + 1];
if (!url || !/^https?:\/\/[^/]+\/.+\/maple_care_health_plan$/.test(url) || args.indexOf("--skill") < 0 || !skill) {
  console.error("Usage: node tools/set_partner_url.mjs <URL ending in /maple_care_health_plan> --skill <skill folder>");
  process.exit(2);
}
const clinic = resolve(import.meta.dirname, "../clinic");
const hoconPath = join(clinic, "visit_ready_clinic.hocon");
const manifestPath = join(clinic, "agent-manifest.json");

const build = () => execFileSync("node", [join(resolve(skill), "scripts/build_network.mjs"), "visit_ready_clinic.hocon", "--manifest", "agent-manifest.json"],
  {cwd: clinic, encoding: "utf8", stdio: ["ignore", "pipe", "pipe"]});
const toolName = (output) => output.match(/Partner tools: (\S+) ->/)[1];

const oldName = toolName(build());
let hocon = readFileSync(hoconPath, "utf8");
hocon = hocon.replace(/https?:\/\/[^"\s]+\/maple_care_health_plan/g, url);
writeFileSync(hoconPath, hocon);
const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
manifest.allowed_peers = [new URL(url).origin];
writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + "\n");

const newName = toolName(build());
if (newName !== oldName) {
  writeFileSync(hoconPath, readFileSync(hoconPath, "utf8").split(`ask ${oldName},`).join(`ask ${newName},`));
}
const output = build();
const problems = output.split("\n").filter((line) => /^(WARNING|ERROR)/.test(line));
console.log(`Partner: ${url}\nTool name: ${newName}\nAllowed peer: ${manifest.allowed_peers[0]}`);
if (problems.length) {
  console.log(problems.join("\n"));
  process.exit(1);
}
console.log("OK: clinic rebuilt.");
