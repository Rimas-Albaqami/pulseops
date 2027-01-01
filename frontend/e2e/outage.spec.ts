/** Breaks a real service and follows the outage through the worker, the app and the inbox. */
import { expect, test, type APIRequestContext } from "@playwright/test";

const MAIL = process.env.MAIL_URL ?? "http://localhost:8025";
const TARGET = process.env.TARGET_URL ?? "http://localhost:9000"; // as seen from here
const INSIDE = process.env.TARGET_HOST ?? "demo"; // as seen from the worker

async function email(request: APIRequestContext, to: string, subject: string) {
  let id = "";
  await expect(async () => {
    const found = await request.get(`${MAIL}/api/v1/search`, { params: { query: `to:${to}` } });
    const { messages } = (await found.json()) as { messages: { ID: string; Subject: string }[] };
    id = messages.find((m) => m.Subject === subject)?.ID ?? "";
    expect(id).not.toBe("");
  }).toPass({ timeout: 30_000 });
  return ((await (await request.get(`${MAIL}/api/v1/message/${id}`)).json()) as { Text: string }).Text;
}

test("an outage is noticed, emailed, handled and resolved", async ({ page, request }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const address = `ops-${Date.now()}@example.com`;
  await request.post(`${TARGET}/search/up`);

  // Account and confirmed email
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Demo User");
  await page.getByLabel("Email").fill(address);
  await page.getByLabel("Password").fill("Str0ngPassw0rd");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Add the first service to watch" })).toBeVisible();
  const text = await email(request, address, "Confirm your email for PulseOps");
  await page.goto(`/confirm#${text.match(/confirm#(\S+)/)![1]}`);
  await expect(page.getByRole("heading", { name: "Your email is confirmed" })).toBeVisible();
  await page.getByRole("link", { name: "Go to PulseOps" }).click();

  // Try the settings, then add the service
  await page.getByRole("link", { name: "Add service" }).click();
  await page.getByLabel("Name").fill("Search API");
  await page.getByLabel("Address").fill("http://127.0.0.1:5432/");
  await page.getByRole("button", { name: "Test now" }).click();
  await expect(page.getByText("Private addresses cannot be monitored")).toBeVisible();
  await page.getByLabel("Address").fill(`http://${INSIDE}:9000/search`);
  await page.getByLabel("Text the answer must contain").fill("database: ok");
  await page.getByLabel("Check every").selectOption("5");
  await page.getByLabel("Give up after (seconds)").fill("3");
  await page.getByRole("button", { name: "Test now" }).click();
  await expect(page.getByText(/Healthy, status 200/)).toBeVisible();
  await page.getByRole("button", { name: "Add service" }).click();
  await expect(page.getByText("Up", { exact: true })).toBeVisible({ timeout: 20_000 });

  // Break it
  await request.post(`${TARGET}/search/down`);
  await page.getByRole("link", { name: "Services" }).click();
  await expect(page.getByRole("heading", { name: "Search API is down" })).toBeVisible({ timeout: 40_000 });
  expect(await email(request, address, "Search API is down")).toContain("Status 503 instead of 200");

  // Handle it
  await page.getByRole("link", { name: "Incidents" }).click();
  await expect(page.getByRole("heading", { name: "1 active incident" })).toBeVisible();
  await page.getByRole("link", { name: /Search API/ }).click();
  await page.getByRole("button", { name: "I am handling this" }).click();
  await expect(page.getByText("Marked as being handled")).toBeVisible();
  await page.getByLabel("Add a note").fill("Restarted the database");
  await page.getByRole("button", { name: "Save note" }).click();
  await expect(page.getByText("Restarted the database")).toBeVisible();

  // Repair it
  await request.post(`${TARGET}/search/up`);
  await expect(page.getByRole("heading", { name: /^Search API was down for/ })).toBeVisible({ timeout: 40_000 });
  expect(await email(request, address, "Search API has recovered")).toContain("Duration:");
  await page.reload();
  await expect(page.getByText("Restarted the database")).toBeVisible();

  const [csv] = await Promise.all([
    page.waitForEvent("download"),
    page
      .getByRole("link", { name: "Incidents" })
      .click()
      .then(() => page.getByRole("button", { name: "Download CSV report" }).click()),
  ]);
  expect(csv.suggestedFilename()).toBe("pulseops-incidents.csv");

  // Pause and delete
  await page.getByRole("link", { name: "Services" }).click();
  await page.getByRole("link", { name: "Search API" }).click();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByText("Paused", { exact: true })).toBeVisible();
  page.on("dialog", (d) => d.accept());
  await page.getByRole("button", { name: "Delete" }).click();
  await expect(page.getByRole("heading", { name: "Add the first service to watch" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("no page is wider than a phone", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Phone User");
  await page.getByLabel("Email").fill(`phone-${Date.now()}@example.com`);
  await page.getByLabel("Password").fill("Str0ngPassw0rd");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("link", { name: "Add service" }).click();
  await page.getByLabel("Name").fill("A service with quite a long name");
  await page.getByLabel("Address").fill(`http://${INSIDE}:9000/shop?with=a-very-long-address-that-has-no-spaces-at-all`);
  await page.getByRole("button", { name: "Add service" }).click();
  await expect(page.getByRole("heading", { name: "Latest checks" })).toBeVisible();
  const service = new URL(page.url()).pathname;
  for (const path of ["/", service, `${service}/edit`, "/incidents", "/account"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForTimeout(500);
    const extra = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(extra, path).toBe(0);
  }
});
