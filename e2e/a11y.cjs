// Automated accessibility audit (axe-core, WCAG 2.1 A/AA rules) of every screen as the right role. Exits 1 on violations.
const { chromium } = require("playwright");
const fs = require("fs");
const axe = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const BASE = process.env.BASE_URL || "http://127.0.0.1:5173", PW = "Demo-Pass-123";
const ROUTES = {
  null: ["/", "/restaurants", "/restaurants/desert-bloom-cafe", "/offers", "/login", "/register"],
  "student@demo.fodee": ["/dining", "/my-payments", "/student-verification", "/profile", "/notifications", "/support"],
  "owner1@demo.fodee": ["/restaurant", "/restaurant/bills", "/restaurant/menu", "/restaurant/discounts", "/restaurant/settlements"],
  "admin@demo.fodee": ["/admin", "/admin/restaurants", "/admin/students", "/admin/commission", "/admin/settlements", "/admin/marketing", "/admin/support", "/admin/users", "/admin/cities", "/admin/audit"],
};
(async () => {
  const browser = await chromium.launch(); const found = {}; let screens = 0;
  for (const [email, paths] of Object.entries(ROUTES)) {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } }); const page = await ctx.newPage();
    if (email !== "null") { await page.goto(BASE + "/login"); await page.fill("input[type=email]", email); await page.fill("input[type=password]", PW); await page.click("button[type=submit]"); await page.waitForTimeout(1200); }
    for (const p of paths) {
      await page.goto(BASE + p, { waitUntil: "domcontentloaded" }); await page.waitForTimeout(900);
      await page.evaluate(axe);
      const r = await page.evaluate(() => axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }));
      screens++;
      for (const v of r.violations) (found[v.id] ??= { impact: v.impact, help: v.help, where: [] }).where.push(`${p} (${v.nodes.length}) e.g. ${v.nodes[0].target.join(" ")}`);
    }
    await ctx.close();
  }
  await browser.close();
  console.log(`${screens} screens audited`);
  const ids = Object.keys(found);
  if (!ids.length) { console.log("No WCAG A/AA violations found"); return; }
  for (const id of ids) console.log(`\n[${found[id].impact}] ${id}: ${found[id].help}\n  ` + found[id].where.slice(0, 6).join("\n  "));
  process.exitCode = 1;
})();
