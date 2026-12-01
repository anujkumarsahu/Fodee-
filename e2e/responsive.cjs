// Visits every route as the right role at phone/tablet/desktop widths; fails on horizontal overflow or console errors; saves screenshots.
const { chromium } = require("playwright");
const fs = require("fs");
const BASE = process.env.BASE_URL || "http://127.0.0.1:5173", PW = "Demo-Pass-123", OUT = process.env.OUT || "/tmp/fodee-shots";
fs.mkdirSync(OUT, { recursive: true });
const ROUTES = {
  null: ["/", "/restaurants", "/restaurants/desert-bloom-cafe", "/offers", "/login", "/register"],
  "student@demo.fodee": ["/dining", "/my-payments", "/student-verification", "/profile", "/notifications", "/support"],
  "owner1@demo.fodee": ["/restaurant", "/restaurant/bills", "/restaurant/menu", "/restaurant/discounts", "/restaurant/settlements"],
  "admin@demo.fodee": ["/admin", "/admin/restaurants", "/admin/students", "/admin/commission", "/admin/settlements", "/admin/marketing", "/admin/support", "/admin/users", "/admin/cities", "/admin/audit"],
};
const SIZES = { phone: [360, 740], tablet: [768, 1024], desktop: [1280, 800] };
(async () => {
  const browser = await chromium.launch(); const problems = []; let n = 0;
  for (const [email, paths] of Object.entries(ROUTES)) for (const [label, [w, h]] of Object.entries(SIZES)) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h } }); const page = await ctx.newPage();
    page.on("pageerror", (e) => problems.push(`${label} pageerror: ${e.message}`));
    page.on("console", (m) => m.type() === "error" && !/ERR_TUNNEL|fonts\.g|favicon/.test(m.text()) && problems.push(`${label} console: ${m.text().slice(0, 140)}`));
    if (email !== "null") { await page.goto(BASE + "/login"); await page.fill("input[type=email]", email); await page.fill("input[type=password]", PW); await page.click("button[type=submit]"); await page.waitForTimeout(1200); }
    for (const p of paths) {
      await page.goto(BASE + p, { waitUntil: "domcontentloaded" }); await page.waitForTimeout(900);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (over > 1) problems.push(`OVERFLOW ${over}px  ${label} ${p}`);
      await page.screenshot({ path: `${OUT}/${label}-${p.replace(/\W+/g, "_") || "home"}.png`, fullPage: true }); n++;
    }
    await ctx.close();
  }
  await browser.close();
  console.log(`${n} screens checked`); console.log(problems.length ? "PROBLEMS:\n" + [...new Set(problems)].join("\n") : "No overflow or console errors");
})();
