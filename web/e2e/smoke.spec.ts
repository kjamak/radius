import { expect, test, type Page } from "@playwright/test";

const IGNORED = [/GL Driver Message/, /layers\[[\w-]+\]\.filter/]; // headless GPU + basemap style noise

function trackConsole(page: Page): string[] {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error" && !IGNORED.some((re) => re.test(m.text()))) problems.push(m.text());
  });
  return problems;
}

test("loads with an example, searches a brand, enforces a rule and exports", async ({ page }) => {
  const problems = trackConsole(page);
  await page.goto("/");

  // 1. Instant example: a brand, a count and circles, without any input.
  await expect(page.locator("#brand-input")).toHaveValue("Starbucks");
  await expect(page.locator("#count")).not.toHaveText("–");
  await expect(page.locator("body.map-ready")).toBeAttached({ timeout: 20_000 });
  await expect(page.locator("#coverage-value")).toHaveText(/\d+%/);

  // 2. Keyboard brand search.
  // The full list opens on focus and must paint above the panel sections below it.
  await page.locator("#brand-input").click();
  const list = await page.locator("#brand-list").boundingBox();
  expect(list?.height).toBeGreaterThan(200);
  const onTop = await page.evaluate(
    ([x, y]) => document.elementFromPoint(x ?? 0, y ?? 0)?.closest("#brand-list") !== null,
    [(list?.x ?? 0) + 40, (list?.y ?? 0) + (list?.height ?? 0) - 8],
  );
  expect(onTop).toBe(true);
  await page.locator("#brand-input").fill("philz");
  await expect(page.getByRole("option", { name: /Philz Coffee/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/b=philz-coffee/);
  const count = Number(await page.locator("#count").textContent());
  expect(count).toBeGreaterThan(0);

  // 3. A platform rule blocks export with a plain message.
  await page.locator("#radius-input").fill("0.5");
  await expect(page.locator("#alerts")).toContainText("Meta requires a radius of at least 0.63 mi");
  await expect(page.locator("#btn-csv")).toBeDisabled();
  await page.locator("#radius-input").fill("1");
  await expect(page.locator("#alerts")).toBeEmpty();

  // 4. Export through the API.
  const downloadPromise = page.waitForEvent("download");
  await page.locator("#btn-csv").click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("radius-philz-coffee-meta-1mi.csv");
  await expect(page.locator("#export-status")).toContainText(`(${String(count)} location`);

  // 5. The URL reproduces the view.
  await page.reload();
  await expect(page.locator("#brand-input")).toHaveValue("Philz Coffee");
  await expect(page.locator("#radius-input")).toHaveValue("1");
  expect(problems).toEqual([]);
});

test("explains a failed export and offers a retry", async ({ page }) => {
  await page.route("**/api/export", (route) => route.abort("connectionrefused"));
  await page.goto("/?b=starbucks&p=google&r=1&u=mi");
  await expect(page.locator("#btn-csv")).toHaveText("Download Ads Editor CSV");
  await page.locator("#btn-csv").click();
  await expect(page.locator("#export-status")).toContainText("Could not reach the export service");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("rejects a response that is not from the export service", async ({ page }) => {
  // What a static host returns for an unknown path when the API URL is misconfigured.
  await page.route("**/api/export", (route) =>
    route.fulfill({ status: 200, contentType: "text/html", body: "<!doctype html><title>Radius</title>" }),
  );
  await page.goto("/?b=starbucks&p=google&r=1&u=mi");
  let downloaded = false;
  page.on("download", () => {
    downloaded = true;
  });
  await page.locator("#btn-csv").click();
  await expect(page.locator("#export-status")).toContainText("unexpected response");
  expect(downloaded).toBe(false);
});

test("shows a designed error when the data cannot load", async ({ page }) => {
  await page.route("**/data/places.json", (route) => route.fulfill({ status: 500 }));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Couldn’t load the city data" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});
