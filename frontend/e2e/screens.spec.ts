import { type Page, expect, test } from "@playwright/test";

const SHOTS = process.env.SHOT_DIR; // set to save full-page screenshots for visual review

async function noHorizontalOverflow(page: Page) {
  const report = await page.evaluate(() => {
    const overflow = document.documentElement.scrollWidth - window.innerWidth;
    // Name the outermost element that sticks out, to make failures actionable.
    const culprits = [...document.querySelectorAll("body *")]
      .filter((el) => el.getBoundingClientRect().right > window.innerWidth + 1)
      .filter((el) => !el.parentElement || el.parentElement.getBoundingClientRect().right <= window.innerWidth + 1)
      .slice(0, 3)
      .map((el) => `${el.tagName.toLowerCase()}.${String(el.className).slice(0, 80)} (${Math.round(el.getBoundingClientRect().width)}px)`);
    return { overflow, culprits };
  });
  expect(report.overflow, `page scrolls horizontally; widest: ${report.culprits.join(" | ")}`).toBeLessThanOrEqual(1);
}

async function shot(page: Page, name: string, project: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${project}-${name}.png`, fullPage: true });
}

async function signIn(page: Page, role: string) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.goto("/login");
  await page.getByRole("button", { name: new RegExp(`^${role}`) }).click();
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

async function navigate(page: Page, label: string, isNarrow: boolean) {
  if (isNarrow) await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: label }).click();
}

test("tour every screen without errors or overflow", async ({ page }, info) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  const narrow = info.project.name !== "desktop";
  const p = info.project.name;

  await page.goto("/login");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await shot(page, "01-login", p);
  await noHorizontalOverflow(page);

  await signIn(page, "Owner");
  await expect(page.getByText(/Good (morning|afternoon|evening), Asha/)).toBeVisible();
  await shot(page, "02-dashboard", p);
  await noHorizontalOverflow(page);

  const screens: [string, string, RegExp][] = [
    ["RFQs", "03-rfqs", /^RFQs$/],
    ["Quotations", "04-quotations", /^Quotations$/],
    ["Machines", "05-machines", /^Machines$/],
    ["Materials & rates", "06-materials", /^Materials & rates$/],
    ["Users & roles", "07-users", /^Users & roles$/],
    ["Organisation & plan", "08-organisation", /^Organisation & plan$/],
    ["Audit log", "09-audit", /^Audit log$/],
    ["System status", "10-system", /^System status$/],
  ];
  for (const [label, file, heading] of screens) {
    await navigate(page, label, narrow);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await shot(page, file, p);
    await noHorizontalOverflow(page);
  }

  // RFQ workspace tabs
  await page.goto("/rfqs/r1");
  for (const [tab, file] of [["Overview", "11-rfq-overview"], ["Documents", "12-rfq-documents"], ["Drawing analysis", "13-rfq-analysis"], ["Process & quality", "14-rfq-planning"], ["Feasibility", "15-rfq-feasibility"], ["Costing", "16-rfq-costing"], ["Quotation", "17-rfq-quotation"]]) {
    await page.getByRole("tab", { name: tab! }).click();
    await expect(page.getByRole("tab", { name: tab! })).toHaveAttribute("aria-selected", "true");
    await shot(page, file!, p);
    await noHorizontalOverflow(page);
  }

  // Real calculation against the backend engine
  await page.getByRole("tab", { name: "Costing" }).click();
  await page.getByRole("button", { name: "Pre-fill from RFQ data" }).click();
  await page.getByLabel(/Secondary operations/).fill("12"); // outsourced plating, per vendor quote
  await page.getByRole("button", { name: "Calculate" }).click();
  const result = page.locator("section", { has: page.getByRole("heading", { name: "Result" }) });
  await expect(result.getByText("Calculated by backend engine piece-cost/0.1")).toBeVisible();
  // Same inputs as approved estimate v1 → the backend engine must reproduce ₹555.45 exactly
  await expect(result.getByText("₹555.45")).toBeVisible();
  await shot(page, "18-costing-result", p);

  // Review screen with pending values, and a quotation document
  await page.goto("/rfqs/r3?tab=analysis");
  await expect(page.getByText("Engineering review required")).toBeVisible();
  await shot(page, "19-review-pending", p);
  await noHorizontalOverflow(page);
  await page.goto("/quotations/qt1");
  await expect(page.getByText("QUOTATION", { exact: true })).toBeVisible();
  await shot(page, "20-quotation-doc", p);
  await noHorizontalOverflow(page);

  // Modal on a small screen
  await page.goto("/rfqs");
  await page.getByRole("button", { name: "New RFQ" }).click();
  await expect(page.getByRole("dialog", { name: "New RFQ" })).toBeVisible();
  await shot(page, "21-new-rfq-modal", p);
  await page.keyboard.press("Escape");

  // Platform admin
  await signIn(page, "Platform admin");
  await expect(page.getByRole("heading", { level: 1, name: "Platform admin" })).toBeVisible();
  await noHorizontalOverflow(page);

  expect(errors, `console/page errors:\n${errors.join("\n")}`).toEqual([]);
});
