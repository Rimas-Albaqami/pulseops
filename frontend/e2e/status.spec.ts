/** A customer without an account follows an outage that is also announced in the team chat. */
import { expect, test } from "@playwright/test";

const TARGET = process.env.TARGET_URL ?? "http://localhost:9000"; // as seen from here
const INSIDE = process.env.TARGET_HOST ?? "demo"; // as seen from the worker

test("an outage reaches the chat and the public page, without private details", async ({ page, request, browser }) => {
  const slug = `shop-${Date.now()}`;
  const name = `Payments ${slug}`;
  await request.post(`${TARGET}/payments/up`);
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Status User");
  await page.getByLabel("Email").fill(`${slug}@example.com`);
  await page.getByLabel("Password").fill("Str0ngPassw0rd");
  await page.getByRole("button", { name: "Create account" }).click();

  // Connect the chat and create the page
  await page.getByRole("link", { name: "Account" }).click();
  await page.getByLabel("Webhook address").fill("https://evil.example/hook");
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByText("Use a webhook address from Slack or Discord.")).toBeVisible();
  await page.getByLabel("Webhook address").fill(`http://${INSIDE}:9000/chat`);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByText("Test chat is connected.")).toBeVisible();
  await page.getByLabel("Page title").fill("Example shop");
  await page.getByLabel("Page address").fill(slug);
  await page.getByRole("button", { name: "Create page" }).click();
  await expect(page.getByRole("link", { name: "Open the page" })).toBeVisible();

  // One public and one private service
  for (const [service, shown] of [[name, true], ["Internal admin", false]] as const) {
    await page.getByRole("link", { name: "Services" }).click();
    await page.getByRole("link", { name: "Add service" }).click();
    await page.getByLabel("Name").fill(service);
    await page.getByLabel("Address").fill(`http://${INSIDE}:9000/${shown ? "payments" : "shop"}`);
    await page.getByLabel("Give up after (seconds)").fill("3");
    await page.getByLabel("Check every").selectOption("5");
    await page.getByLabel("Good checks to recover").fill("1");
    if (shown) await page.getByLabel("Show on my public status page").check();
    await page.getByRole("button", { name: "Add service" }).click();
    await expect(page.getByRole("heading", { name: "Latest checks" })).toBeVisible();
  }

  const visitor = await (await browser.newContext()).newPage();
  await visitor.setViewportSize({ width: 360, height: 780 });
  await visitor.goto(`/status/${slug}`);
  await expect(visitor.getByRole("heading", { name: "Everything is working" })).toBeVisible({ timeout: 40_000 });
  await expect(visitor).toHaveTitle("Example shop status");

  await request.post(`${TARGET}/payments/down`);
  await expect(visitor.getByRole("heading", { name: `${name} is down` })).toBeVisible({ timeout: 60_000 });
  await expect(async () => {
    expect(await (await request.get(`${TARGET}/chat`)).text()).toContain(`${name} is down.`);
  }).toPass({ timeout: 30_000 });
  const seen = await visitor.locator("body").innerText();
  for (const secret of ["Internal admin", ":9000", "503", "@example.com"]) expect(seen).not.toContain(secret);
  const extra = await visitor.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(extra).toBe(0);

  await request.post(`${TARGET}/payments/up`);
  await expect(visitor.getByRole("heading", { name: "Everything is working" })).toBeVisible({ timeout: 60_000 });
  await expect(visitor.getByText(`${name} was down for`)).toBeVisible();

  // Taken offline means gone
  await page.getByRole("link", { name: "Account" }).click();
  await page.getByRole("button", { name: "Take it offline" }).click();
  await expect(page.getByRole("button", { name: "Create page" })).toBeVisible();
  await visitor.reload();
  await expect(visitor.getByRole("heading", { name: "There is no status page at this address." })).toBeVisible();
});
