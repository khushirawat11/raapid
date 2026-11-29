// Browser smoke test for a running frontend + backend (local or deployed).
// Usage: node scripts/smoke_ui.mjs <frontendUrl> [--shots <dir>] [--expect-rate-limit] [--api-down-check <apiUrlToStop>]
// Writes a JSON report to ./smoke_ui_report.json (or --out). Every check is an actual interaction.
import { chromium } from "playwright";
import fs from "node:fs";

const args = process.argv.slice(2);
const base = args[0].replace(/\/+$/, "");
const opt = (k) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : undefined; };
const shots = opt("--shots"), out = opt("--out") || "smoke_ui_report.json";
const results = [];
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
let consoleErrors = [];
page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
page.on("pageerror", (e) => consoleErrors.push(String(e)));

async function check(name, fn) {
  const t = Date.now();
  try { const d = await fn(); results.push({ check: name, passed: true, detail: d || "ok", ms: Date.now() - t }); console.log("PASS", name); }
  catch (e) { results.push({ check: name, passed: false, detail: String(e).slice(0, 300), ms: Date.now() - t }); console.log("FAIL", name, "->", String(e).slice(0, 200)); }
}
const go = async (r) => { await page.goto(`${base}/#/${r}`); await page.waitForLoadState("networkidle"); };
const shot = async (n) => shots && page.screenshot({ path: `${shots}/${n}.png`, fullPage: true });
const runExample = async (prefix) => {
  await go("case-analysis");
  await page.locator("button.chip", { hasText: prefix }).first().click();
  await page.getByRole("button", { name: /Run pipeline/ }).click();
  await page.waitForFunction(() => !document.querySelector("button.primary .spinner"), null, { timeout: 30000 });
};

await check("frontend loads + mock/embedder badges", async () => {
  await go("overview");
  await page.locator("text=/mock/i >> visible=true").first().waitFor({ timeout: 15000 });
  const txt = await page.textContent("body");
  if (!/MiniLM|fastembed|neural/i.test(txt)) throw new Error("embedding badge not shown");
  await shot("ui_overview");
  return "overview rendered";
});
await check("document explorer lists 10 documents", async () => {
  await go("documents");
  await page.getByText("DOC-010", { exact: true }).first().waitFor();
  const n = await page.getByText(/^DOC-0(0[1-9]|10)$/).count();
  if (n < 10) throw new Error(`only ${n} doc labels`);
  return `${n} doc labels`;
});
await check("supported case + traceability drawer shows verbatim quote", async () => {
  await runExample("P-1001 · Does the patient have type 2 diabetes");
  await page.getByText(/Ready for review/i).first().waitFor();
  await page.locator(".finding").first().click();
  await page.getByText(/stage 3b/).first().waitFor();
  await shot("ui_drawer");
  await page.keyboard.press("Escape");
  return "READY_FOR_REVIEW; quote visible";
});
await check("contradiction case shows conflict + timeline", async () => {
  await runExample("Is heart failure an active condition");
  await page.getByText(/Conflict detected/i).first().waitFor();
  const body = await page.textContent("body");
  if (!/DOC-002/.test(body) || !/DOC-004/.test(body)) throw new Error("conflicting sources not shown");
  await shot("ui_conflict");
  return "conflict + both sources shown";
});
await check("irrelevant query abstains with explanation", async () => {
  await runExample("best pizza topping");
  await page.getByText(/Abstained/i).first().waitFor();
  const body = await page.textContent("body");
  if (!/not called/i.test(body)) throw new Error("missing 'LLM not called' note");
  return "abstained; LLM not called";
});
await check("evidence ledger shows source excerpts", async () => {
  await go("evidence-ledger");
  await page.getByText(/Type 2 diabetes with diabetic chronic kidney disease/).first().waitFor();
  return "ledger rows present";
});
await check("evaluation center runs suite + retrieval comparison", async () => {
  await go("evaluation");
  await page.getByRole("button", { name: /Run evaluation suite/ }).click();
  await page.getByText(/of 16 passed|16\/16/).first().waitFor({ timeout: 60000 });
  await page.getByText(/Retrieval comparison/i).first().waitFor();
  await shot("ui_evaluation");
  return "suite ran; comparison shown";
});
await check("review queue loads", async () => {
  await go("human-review");
  await page.getByText(/Human Review/i).first().waitFor();
  return "queue page rendered";
});
const errsBefore = consoleErrors.filter((e) => !/429|Too Many/i.test(e));
results.push({ check: "no browser console errors (functional flows)", passed: errsBefore.length === 0, detail: errsBefore.slice(0, 3).join(" | ") || "none", ms: 0 });
console.log(errsBefore.length ? "FAIL" : "PASS", "no browser console errors");

await check("no secrets in shipped JS", async () => {
  const html = await (await fetch(base + "/")).text();
  const assets = [...html.matchAll(/src="([^"]+\.js)"/g)].map((m) => m[1]);
  for (const a of assets) {
    const js = await (await fetch(new URL(a, base + "/").href)).text();
    if (/sk-ant-|ANTHROPIC_API_KEY|x-api-key/i.test(js)) throw new Error("secret-like string in " + a);
  }
  return `${assets.length} bundle(s) clean`;
});
if (args.includes("--expect-rate-limit")) {
  await check("rate limit shows friendly 429 message", async () => {
    await go("case-analysis");
    await page.locator("button.chip", { hasText: "best pizza topping" }).first().click();
    for (let i = 0; i < 40; i++) {
      await page.getByRole("button", { name: /Run pipeline/ }).click();
      await page.waitForFunction(() => !document.querySelector("button.primary .spinner"), null, { timeout: 30000 });
      if (/Too many requests/i.test(await page.textContent("body"))) { await shot("ui_rate_limited"); return `429 message after ${i + 1} runs`; }
    }
    throw new Error("no rate-limit message after 40 runs");
  });
}
const stop = opt("--api-down-check");
if (stop) {
  await check("backend unavailable shows banner with Retry", async () => {
    fs.writeFileSync(stop, "stop"); // signal file: the harness stops the backend when it sees this
    await new Promise((r) => setTimeout(r, 2500));
    await page.goto(`${base}/#/overview`);
    await page.reload();  // a hash-only navigation would not re-run the app's startup health check
    await page.getByText(/MedNexa API unavailable/).first().waitFor({ timeout: 20000 });
    await page.getByRole("button", { name: "Retry" }).first().waitFor();
    await shot("ui_api_down");
    return "banner + Retry shown";
  });
}
await browser.close();
const passed = results.filter((r) => r.passed).length;
fs.writeFileSync(out, JSON.stringify({ frontend: base, ran_at: new Date().toISOString(), passed, total: results.length, checks: results }, null, 2));
console.log(`\n${passed}/${results.length} UI checks passed -> ${out}`);
process.exit(passed === results.length ? 0 : 1);
