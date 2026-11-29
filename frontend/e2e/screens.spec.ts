import { readFileSync } from "node:fs";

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

const RFQ = (n: number) => `20000000-0000-4000-8000-${String(n).padStart(12, "0")}`;

/** Drop the session the way a real sign-out does: refresh cookie and the local session hint together. */
async function signOut(page: Page) {
  await page.context().clearCookies();
  if (page.url().startsWith("http")) await page.evaluate(() => localStorage.clear());
}

/** Sign in through the real API with a seeded demo account (`python -m app.cli seed-demo`). */
async function signIn(page: Page, role: string) {
  await signOut(page);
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
    ["Assemblies", "04b-assemblies", /^Assemblies$/],
    ["Reports", "04c-reports", /^Reports$/],
    ["Benchmarks", "04d-benchmarks", /^Benchmarks$/],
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
  await page.goto(`/rfqs/${RFQ(1)}`);
  for (const [tab, file] of [["Overview", "11-rfq-overview"], ["Documents", "12-rfq-documents"], ["Drawing analysis", "13-rfq-analysis"], ["Process & quality", "14-rfq-planning"], ["Feasibility", "15-rfq-feasibility"], ["Costing", "16-rfq-costing"], ["VA/VE", "16b-rfq-vave"], ["Quotation", "17-rfq-quotation"]]) {
    await page.getByRole("tab", { name: tab! }).click();
    await expect(page.getByRole("tab", { name: tab! })).toHaveAttribute("aria-selected", "true");
    await shot(page, file!, p);
    await noHorizontalOverflow(page);
  }

  // Engineer review first: confirm the extracted material so costing may use it (pending readings are never used)
  await page.getByRole("tab", { name: "Drawing analysis" }).click();
  await expect(page.getByRole("heading", { name: "Extracted characteristics" })).toBeVisible();
  const confirmMaterial = page.getByRole("button", { name: "Confirm Material" });
  if (await confirmMaterial.count()) {
    await confirmMaterial.first().click(); // an earlier viewport's run may already have confirmed it
    await expect(confirmMaterial).toHaveCount(0);
  }

  // Real calculation: rebuild the seeded flange estimate through the editor. Rates come from the live masters
  // (resolved server-side), so the result must equal the engineer-approved v1 exactly.
  await page.getByRole("tab", { name: "Costing" }).click();
  await page.getByRole("button", { name: "Pre-fill from RFQ data" }).click();
  await page.getByLabel(/Gross \(stock\) weight/).fill("2.85");
  await page.getByLabel(/Finished \(net\) weight/).fill("1.10");
  await page.getByLabel("Weight kg").first().fill("1.10"); // zinc plating is charged per kg of finished part
  await page.getByRole("button", { name: "Add operation" }).click();
  await page.getByLabel(/^Operation$/).last().fill("50 Deburr");
  await page.getByLabel(/Setup min/).last().fill("0");
  await page.getByLabel(/Cycle min\/pc/).last().fill("1");
  await page.getByLabel(/Machine ₹\/h/).last().fill("0");
  await page.getByLabel(/Operator ₹\/h/).last().fill("150");
  await page.getByRole("button", { name: "Add secondary operation" }).click();
  await page.getByLabel(/^Process$/).last().selectOption({ label: "Packing (VCI bag + carton)" });
  await page.getByRole("button", { name: "Calculate" }).click();
  const result = page.locator("section", { has: page.getByRole("heading", { name: "Result" }) });
  await expect(result.getByText("Price per piece")).toBeVisible();
  await expect(result.getByText("₹588.32")).toBeVisible(); // = approved estimate v1 (seed-demo)
  await expect(page.getByText("Version 1").first()).toBeVisible();
  await shot(page, "18-costing-result", p);

  // Engineering is live: the seeded feasibility verdict and the RFQ-1002 VA/VE saving come from the server engines
  await page.getByRole("tab", { name: "Feasibility" }).click();
  await expect(page.getByText("Feasible with outsourcing").first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Assumptions" })).toBeVisible();
  await page.goto(`/rfqs/${RFQ(2)}?tab=vave`);
  await expect(page.getByText("Ask the customer to relax the ground features")).toBeVisible();
  await expect(page.getByText(/₹193\.78 \(16\.0%\)/)).toBeVisible();
  await shot(page, "18b-rfq-vave", p);
  await noHorizontalOverflow(page);

  // Live documents: upload a real PDF to a draft RFQ, see it listed, download identical bytes
  const pdf = Buffer.from(
    "%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n",
  );
  const name = `tour-${p}-${Date.now()}.pdf`;
  await page.goto(`/rfqs/${RFQ(6)}?tab=documents`);
  await page.getByLabel("Upload documents").setInputFiles({ name, mimeType: "application/pdf", buffer: pdf });
  await expect(page.locator("li", { hasText: name })).toBeVisible(); // (the name also appears in the toast)
  await shot(page, "12b-documents-live", p);
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: `Download ${name}` }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe(name);
  const saved = await download.path();
  expect(readFileSync(saved).equals(pdf)).toBe(true);

  // Live analysis through the Celery worker: this PDF has no text, so it must say so (and invent nothing)
  await page.getByRole("tab", { name: "Drawing analysis" }).click();
  await page.getByRole("button", { name: /^(Run|Re-run) analysis$/ }).click();
  await expect(page.getByText(/Analysis finished/)).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText(/No readable text was found/).first()).toBeVisible();

  // Review screen with pending values (source file names come from the live documents API), and a quotation document
  await page.goto(`/rfqs/${RFQ(3)}?tab=analysis`);
  await expect(page.getByText("Engineering review required")).toBeVisible();
  await expect(page.getByText("HM-118_scan.pdf · p.1").first()).toBeVisible();
  await expect(page.getByText(/OCR \(scanned page\)/)).toBeVisible(); // real pipeline output from seed-demo
  // Source viewer: the rendered page with the region the value was read from highlighted
  await page.getByRole("button", { name: /^Show .* on the drawing$/ }).first().click();
  await expect(page.getByRole("dialog").getByRole("img")).toBeVisible();
  await expect(page.getByLabel("Source region")).toBeVisible();
  await shot(page, "19b-source-viewer", p);
  await page.keyboard.press("Escape");
  await shot(page, "19-review-pending", p);
  await noHorizontalOverflow(page);
  await page.goto("/quotations");
  await page.getByRole("link", { name: /^Q-\d{4}-\d{4} R\d+$/ }).first().click();
  await expect(page.getByRole("table", { name: "Price summary by quantity" })).toBeVisible();
  await shot(page, "20-quotation-doc", p);
  await noHorizontalOverflow(page);
  await page.goto("/quotation-templates");
  await expect(page.getByRole("heading", { level: 1, name: "Quotation templates" })).toBeVisible();
  await shot(page, "21-quotation-templates", p);
  await noHorizontalOverflow(page);
  await page.goto("/assemblies");
  await page.getByRole("link", { name: /ASM-DEMO-01/ }).click();
  await expect(page.getByRole("button", { name: "Add BOM row" })).toBeVisible();
  await shot(page, "22-assembly", p);
  await noHorizontalOverflow(page);

  // Modal on a small screen
  await page.goto("/rfqs");
  await page.getByRole("button", { name: "New RFQ" }).click();
  await expect(page.getByRole("dialog", { name: "New RFQ" })).toBeVisible();
  await shot(page, "21-new-rfq-modal", p);
  await page.keyboard.press("Escape");

  // Platform admin sees every organisation
  await signIn(page, "Platform admin");
  await expect(page.getByRole("heading", { level: 1, name: "Platform admin" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Demo Precision Components (Demo)" })).toBeVisible();
  await shot(page, "22-platform-admin", p);
  await noHorizontalOverflow(page);

  // Tenant isolation, end to end: a newly registered company sees none of the demo company's data
  await signOut(page);
  await page.goto("/register");
  const stamp = `${p}-${Date.now()}`;
  await page.getByLabel(/Company name/).fill(`Isolation Check ${stamp}`);
  await page.getByLabel(/^City/).fill("Nashik");
  await page.getByLabel(/Your full name/).fill("Isolation Tester");
  await page.getByLabel(/Work email/).fill(`iso-${stamp}@example.com`);
  await page.getByLabel(/^Password/).fill("isolation-pass-1");
  await page.getByLabel(/Confirm password/).fill("isolation-pass-1");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByText(/Good (morning|afternoon|evening), Isolation/)).toBeVisible();
  await page.goto("/rfqs");
  await expect(page.getByText("No RFQs yet")).toBeVisible();
  await page.goto(`/rfqs/${RFQ(1)}`); // the demo company's RFQ id
  await expect(page.getByText("RFQ not found")).toBeVisible();
  await page.goto("/admin/organization");
  await expect(page.getByText("Starter (Trial)")).toBeVisible();

  // The 404 for the other company's RFQ is intentional; anything else is a real error.
  const unexpected = errors.filter((e) => !/status of 404/.test(e));
  expect(unexpected, `console/page errors:\n${unexpected.join("\n")}`).toEqual([]);
});
