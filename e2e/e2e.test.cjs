// Browser end-to-end tests. Run with scripts/e2e.sh (starts API + web on demo data) or point BASE_URL at a running stack.
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
const PW = "Demo-Pass-123";
let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { await browser.close(); });

async function newPage(opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, ...opts });
  const page = await ctx.newPage();
  page.setDefaultTimeout(8000);
  return { ctx, page };
}
async function login(page, email) {
  await page.goto(BASE + "/login");
  await page.fill("input[type=email]", email);
  await page.fill("input[type=password]", PW);
  await page.click("button[type=submit]");
  await page.waitForURL((u) => !u.pathname.startsWith("/login"));
}
const api = (page, path, token, init = {}) => page.evaluate(async ([p, t, i]) => {
  const r = await fetch("/api/v1" + p, { ...i, headers: { "Content-Type": "application/json", ...(t ? { Authorization: "Bearer " + t } : {}), ...(i.headers || {}) } });
  return r.json();
}, [path, token, init]);

test("home shows live offers and restaurants", async () => {
  const { ctx, page } = await newPage();
  await page.goto(BASE + "/");
  await page.getByRole("heading", { name: "Eat out. Pay less." }).waitFor();
  await page.getByText(/% off/).first().waitFor();
  assert.ok(await page.getByText("Desert Bloom Cafe").count());
  await ctx.close();
});

test("refresh token is never exposed to JavaScript (HttpOnly cookie)", async () => {
  const { ctx, page } = await newPage();
  await login(page, "customer@demo.fodee");
  const stored = await page.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }) + document.cookie);
  assert.ok(!/eyJ/.test(stored), "no JWT in storage or document.cookie");
  const cookie = (await ctx.cookies()).find((c) => c.name === "fodee_refresh");
  assert.ok(cookie && cookie.httpOnly && cookie.sameSite === "Lax");
  await page.reload();                       // session restored from the cookie
  await page.getByRole("button", { name: "Log out" }).waitFor();
  await page.getByRole("button", { name: "Log out" }).click();
  await page.getByRole("link", { name: "Log in" }).waitFor();
  assert.equal((await ctx.cookies()).find((c) => c.name === "fodee_refresh")?.value ?? "", "");
  await ctx.close();
});

test("new customer can register and lands signed in", async () => {
  const { ctx, page } = await newPage();
  const email = `e2e${Date.now()}@example.com`;
  await page.goto(BASE + "/register");
  await page.fill('input[autocomplete=name]', "E2E Person");
  await page.fill("input[type=email]", email);
  await page.selectOption("select", "phoenix");
  await page.locator("input[type=password]").nth(0).fill("Str0ng-Pass-123");
  await page.locator("input[type=password]").nth(1).fill("Str0ng-Pass-123");
  await page.locator("input[type=checkbox]").first().check();
  await page.click("button[type=submit]");
  await page.getByRole("button", { name: "Log out" }).waitFor();
  await ctx.close();
});

test("restaurant creates a bill, customer pays it with discounts, owner sees it paid", async () => {
  const owner = await newPage(); const cust = await newPage();
  await login(owner.page, "owner2@demo.fodee");
  await owner.page.goto(BASE + "/restaurant/bills");
  await owner.page.locator('input[type=number]').first().fill("2");
  await owner.page.getByRole("button", { name: "Create bill" }).click();
  await owner.page.getByText("Bill created").waitFor();
  const number = await owner.page.locator("td, li, div").filter({ hasText: /^FD-[A-Z0-9]+$/ }).first().innerText();

  await login(cust.page, "student@demo.fodee");
  await cust.page.goto(BASE + "/dining");
  await cust.page.fill("input", number.trim());
  await cust.page.getByRole("button", { name: "Find my bill" }).click();
  await cust.page.getByText("Total to pay").waitFor();
  await cust.page.getByRole("button", { name: "Pay now" }).click();
  await cust.page.getByText("Waiting for confirmation").waitFor();
  await cust.page.getByRole("button", { name: "Simulate success" }).click();
  await cust.page.getByText("Payment confirmed").waitFor({ timeout: 12000 });

  await owner.page.goto(BASE + "/restaurant/settlements");
  await owner.page.getByText(number.trim()).first().waitFor();
  // both sides were told about the payment
  await cust.page.goto(BASE + "/notifications");
  await cust.page.getByText("Payment confirmed").first().waitFor();
  await cust.page.getByRole("link", { name: /Notifications, \d+ unread/ }).waitFor();
  await owner.ctx.close(); await cust.ctx.close();
});

test("a customer cannot open admin or portal screens", async () => {
  const { ctx, page } = await newPage();
  await login(page, "customer@demo.fodee");
  await page.goto(BASE + "/admin"); await page.waitForURL(BASE + "/");
  await page.goto(BASE + "/restaurant"); await page.waitForURL(BASE + "/");
  await ctx.close();
});

test("admin approves a pending food joint", async () => {
  const { ctx, page } = await newPage();
  await login(page, "admin@demo.fodee");
  await page.goto(BASE + "/admin/restaurants");
  const row = page.locator("tr", { hasText: "Mesa Taco Truck" });
  await row.getByRole("button", { name: "Approve" }).click();
  await page.getByText("Updated").waitFor();
  await row.getByText("Approved").waitFor();
  await ctx.close();
});

test("owner adds a discount that appears on the public offers page", async () => {
  const owner = await newPage(); const pub = await newPage();
  await login(owner.page, "owner3@demo.fodee");
  await owner.page.goto(BASE + "/restaurant/discounts");
  await owner.page.getByRole("button", { name: "+ New discount" }).click();
  const name = `Late night ${Date.now() % 10000}`;
  await owner.page.getByLabel("Name").fill(name);
  await owner.page.getByRole("button", { name: "Save discount" }).click();
  await owner.page.getByText("Discount saved").waitFor();
  await pub.page.goto(BASE + "/offers");
  await pub.page.getByText(name).waitFor();
  await owner.ctx.close(); await pub.ctx.close();
});

for (const path of ["/", "/restaurants", "/offers", "/login", "/restaurants/desert-bloom-cafe"]) {
  test(`phone layout has no horizontal scroll: ${path}`, async () => {
    const { ctx, page } = await newPage({ viewport: { width: 360, height: 740 } });
    await page.goto(BASE + path); await page.waitForLoadState("networkidle");
    const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(over <= 1, `overflow ${over}px`);
    await ctx.close();
  });
}

test("registering the same email twice is refused with a clear message", async () => {
  const email = `dup${Date.now()}@example.com`;
  for (let i = 0; i < 2; i++) {
    const { ctx, page } = await newPage();
    await page.goto(BASE + "/register");
    await page.fill('input[autocomplete=name]', "Dup Person");
    await page.fill("input[type=email]", email);
    await page.selectOption("select", "phoenix");
    await page.locator("input[type=password]").nth(0).fill("Str0ng-Pass-123");
    await page.locator("input[type=password]").nth(1).fill("Str0ng-Pass-123");
    await page.locator("input[type=checkbox]").first().check();
    await page.click("button[type=submit]");
    if (i === 0) await page.getByRole("button", { name: "Log out" }).waitFor();
    else { await page.getByRole("alert").first().waitFor(); assert.equal(await page.getByRole("button", { name: "Log out" }).count(), 0); }
    await ctx.close();
  }
});

test("double-clicking Create bill makes one bill, and the QR opens", async () => {
  const { ctx, page } = await newPage();
  await login(page, "owner1@demo.fodee");
  await page.goto(BASE + "/restaurant/bills");
  await page.locator("input[type=number]").first().fill("3");
  const before = await page.getByRole("row").count();
  await page.getByRole("button", { name: "Create bill" }).dblclick();
  await page.getByText("Bill created").first().waitFor();
  await page.waitForTimeout(800);
  const added = (await page.getByRole("row").count()) - before;
  assert.ok(added <= 1, `double click added ${added} bills`);
  await page.getByRole("button", { name: "Show QR" }).first().click();
  await page.getByRole("img", { name: /QR code for bill/ }).waitFor();
  await ctx.close();
});

test("admin onboards a food joint by choosing an existing account, and a duplicate name is refused", async () => {
  const { ctx, page } = await newPage();
  await login(page, "admin@demo.fodee");
  const name = `E2E Kitchen ${Date.now()}`;
  for (let i = 0; i < 2; i++) {
    await page.goto(BASE + "/admin/restaurants");
    await page.getByRole("button", { name: "+ Onboard food joint" }).click();
    await page.getByLabel("Name", { exact: true }).fill(name);
    await page.getByLabel("Contact email").fill("e2e@example.com");
    await page.getByLabel(/Find the owner/).fill("customer");
    await page.getByLabel("Owner account").selectOption({ index: 1 });
    await page.getByLabel("Street address").fill("1 Test Street");
    await page.getByRole("button", { name: "Save" }).click();
    if (i === 0) await page.getByText("Restaurant saved").waitFor();
    else { await page.getByText(/already exists|already/i).first().waitFor(); }
  }
  await ctx.close();
});
