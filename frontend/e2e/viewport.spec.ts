/**
 * Viewport checks at 360px width (Requirements 2.5, 5.4, 16.5).
 *
 * The public API is mocked with page.route, so no backend is needed.
 *
 * Admin pages are NOT covered: they sit behind an MSAL sign-in guard that
 * redirects to Microsoft Entra ID, which cannot run in a headless test without
 * real credentials. Their 44px targets and 360px layout are covered by the
 * Tailwind classes applied in task 11.1 and by code review.
 */
import { expect, test, type Page } from "@playwright/test";

const SLUG = "acme";

const services = [
  {
    id: "s1",
    name: "Consultation",
    description: "A long description that should wrap nicely on small screens without overflow.",
    image_url: null,
    durations: [15, 30, 45, 60],
    price: 0,
    booking_type: "free",
    session_type: "online",
  },
  {
    id: "s2",
    name: "Deep Tissue Massage With A Very Long Name That Must Wrap",
    description: "In person session.",
    image_url: null,
    durations: [30, 60],
    price: "49.00",
    booking_type: "prepay",
    session_type: "in_person",
  },
];

function slotIso(hour: number): string {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(hour)}:00:00+00:00`;
}

async function mockApi(page: Page) {
  await page.route("**/api/public/tenants/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

    if (path.endsWith("/slots")) {
      return json({
        timezone: "UTC",
        date: url.searchParams.get("date"),
        duration: Number(url.searchParams.get("duration")),
        slots: [9, 10, 11, 12, 13, 14, 15, 16].map(slotIso),
      });
    }
    if (path.endsWith("/services")) return json(services);
    const m = path.match(/\/services\/([^/]+)$/);
    if (m) return json(services.find((s) => s.id === m[1]) ?? services[0]);
    if (path.endsWith("/bookings")) return json({}, 500);
    return json({ name: "Acme Studio", timezone: "UTC", tenant_slug: SLUG });
  });
}

async function expectNoHorizontalScroll(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth).toBeLessThanOrEqual(clientWidth);
}

async function expectTouchTargets(page: Page) {
  const controls = page.locator("button:visible, input:visible, select:visible, a:visible");
  const count = await controls.count();
  expect(count).toBeGreaterThan(0);
  for (let i = 0; i < count; i++) {
    const box = await controls.nth(i).boundingBox();
    const label = await controls.nth(i).evaluate((el) => el.outerHTML.slice(0, 80));
    expect(box, label).not.toBeNull();
    expect(box!.height, `height of ${label}`).toBeGreaterThanOrEqual(44);
    expect(box!.width, `width of ${label}`).toBeGreaterThanOrEqual(44);
  }
}

test.beforeEach(async ({ page }) => {
  await mockApi(page);
});

test("service list: no horizontal scroll, single column, 44px targets", async ({ page }) => {
  await page.goto(`/book/${SLUG}`);
  const cards = page.locator("article");
  await expect(cards).toHaveCount(2);

  const boxes = [await cards.nth(0).boundingBox(), await cards.nth(1).boundingBox()];
  expect(boxes[0]!.x).toBeCloseTo(boxes[1]!.x, 0);
  expect(boxes[1]!.y).toBeGreaterThan(boxes[0]!.y + boxes[0]!.height - 1);

  await expectNoHorizontalScroll(page);
  await expectTouchTargets(page);
});

test("service detail and slot picker: no horizontal scroll, 44px targets", async ({ page }) => {
  await page.goto(`/book/${SLUG}`);
  await page.getByRole("button", { name: "View times" }).first().click();
  await expect(page.getByText(/Times shown in/)).toBeVisible();

  await expectNoHorizontalScroll(page);
  await expectTouchTargets(page);
});

test("booking form: no horizontal scroll, 44px targets", async ({ page }) => {
  await page.goto(`/book/${SLUG}`);
  await page.getByRole("button", { name: "View times" }).first().click();
  await expect(page.getByText(/Times shown in/)).toBeVisible();
  await page.locator("ul button").first().click();
  await expect(page.getByLabel("Name")).toBeVisible();

  await expectNoHorizontalScroll(page);
  await expectTouchTargets(page);

  // Validation error state must also fit.
  await page.getByRole("button", { name: "Book" }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await expectNoHorizontalScroll(page);
});
