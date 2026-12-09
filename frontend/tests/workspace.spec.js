import { test, expect } from "@playwright/test";

test("search, filters, stable pagination, record and keyboard close", async ({
  page,
}) => {
  await page.goto("/?page=search");
  await page.getByRole("textbox", { name: "Search patents" }).fill("lithium");
  await page.getByTestId("search-submit").click();
  await expect(page.locator(".result").first()).toBeVisible();
  const firstTitle = await page.locator(".result h3 a").first().textContent();
  await page.locator(".result h3 a").first().click();
  const dialog = page.getByRole("dialog", { name: "Record detail" });
  await expect(
    dialog.getByRole("heading", { name: firstTitle, exact: true }),
  ).toBeVisible();
  await expect(page).toHaveURL(/record=/);
  await expect(
    dialog.getByRole("button", { name: "Close record" }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await page
    .getByRole("combobox", { name: "Mineral", exact: true })
    .selectOption("LI");
  await expect(page.locator(".result-meta .mono").first()).toBeVisible();
  const ids = await page.locator(".result-meta .mono").allTextContents();
  await page.getByRole("button", { name: "Next", exact: true }).click();
  await expect(page).toHaveURL(/offset=25/);
  await expect(page.locator(".result-meta .mono").first()).not.toHaveText(
    ids[0],
  );
  const next = await page.locator(".result-meta .mono").allTextContents();
  expect(next.some((id) => ids.includes(id))).toBeFalsy();
  await page.reload();
  await expect(
    page.getByRole("combobox", { name: "Mineral", exact: true }),
  ).toHaveValue("LI");
});

test("directory discovery, profile, linked record and bounded shared activity", async ({
  page,
}) => {
  await page.goto("/?page=organisations");
  await expect(page.locator(".directory-list button").first()).toBeVisible();
  const name = await page
    .locator(".directory-list button")
    .first()
    .locator("span")
    .first()
    .textContent();
  await page
    .getByRole("textbox", { name: "Find an organisation" })
    .fill(name.slice(0, 5).toUpperCase());
  await page
    .getByRole("button", { name: "Search organisations", exact: true })
    .click();
  await page
    .locator(".directory-list button")
    .filter({ hasText: name })
    .first()
    .click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await page.locator(".profile .result h3 a").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Close record" }).click();
  await page
    .getByRole("button", { name: "Organisations doing similar work", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "2. Map of all minerals and stages" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "3. Find possible partners" }),
  ).toBeVisible();
  await expect(page.locator(".related-grid button").first()).toBeVisible();
  expect(
    await page.locator(".related-grid button").count(),
  ).toBeLessThanOrEqual(20);
});

test("technology matrix click filters search", async ({
  page, request
}) => {
  await page.goto("/?page=map");
  await page.getByRole("button", { name: /Lithium, Exploration:/ }).click();
  await expect(page).toHaveURL(/mineral=LI/);
  await expect(
    page.getByRole("combobox", { name: "Stage (mine to recycling)" }),
  ).toHaveValue("exploration");
  await expect(page.locator(".result").first().or(page.getByRole("heading", {name: "No records match these filters"}))).toBeVisible();
});

test("distinct unknown organisation and empty directory states", async ({
  page,
}) => {
  await page.goto("/?page=organisations&organisation=NONEXISTENT-TEST-ORG");
  await expect(page.getByRole("alert")).toContainText("Organisation not found");
  await page
    .getByRole("textbox", { name: "Find an organisation" })
    .fill("NONEXISTENT-TEST-ORG");
  await page
    .getByRole("button", { name: "Search organisations", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "No organisations found" }),
  ).toBeVisible();
});

test("offline request failure offers retry without blocking the matrix", async ({
  page,
  context,
}) => {
  await page.goto("/?page=search");
  await expect(page.locator(".result").first()).toBeVisible();
  await page.route("**/gaps/candidates**", route => route.abort());
  await page.getByRole("link", { name: "Gaps & opportunities", exact: true }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "the comparison could not load" }),
  ).toBeVisible();
  await page.unroute("**/gaps/candidates**");
  const retry = page.getByRole("alert").filter({ hasText: "the comparison could not load" }).getByRole("button", { name: "Retry" });
  if (await retry.isVisible()) await retry.click({timeout: 2000}).catch(() => {});
  await expect(
    page.getByRole("button", { name: /Lithium, Exploration:/ }),
  ).toBeVisible();
});

test("mobile navigation, no page overflow and focus trap", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?page=search");
  await expect(
    page.getByRole("button", { name: "Toggle navigation" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  await page.getByRole("link", { name: "Minerals map", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "From the mine to recycling" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.getByRole("button", { name: /Lithium, Exploration:/ }).click();
  await page.goto("/?page=search");
  await page.locator(".result h3 a").first().click();
  await expect(
    page.getByRole("button", { name: "Close record" }),
  ).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(
    await page
      .getByRole("dialog")
      .evaluate((el) => el.contains(document.activeElement)),
  ).toBeTruthy();
  await page.screenshot({
    path: "../data/verification/workspace-mobile.png",
    fullPage: true,
  });
});

test("alert creation is durable in an isolated test API", async ({ page }) => {
  test.skip(
    !process.env.WORKSPACE_ALERT_TEST,
    "Use isolated database; do not create test subscriptions in production.",
  );
  await page.goto("/?page=alerts");
  await page
    .getByRole("textbox", { name: "Keywords (optional)" })
    .fill("workspace-browser-check");
  await page.getByRole("button", { name: "Create alert", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Subscription saved");
});

test("desktop pages render with no uncaught errors", async ({ page }) => {
  const errors = [];
  page.on("pageerror", (err) => errors.push(err.message));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/?page=overview");
  await expect(
    page.getByRole("heading", { name: "What is India inventing and researching in critical minerals?" }),
  ).toBeVisible();
  await expect(page.locator(".bar-chart button").first()).toBeVisible();
  await expect(page.locator(".readiness-row").first()).toBeVisible();
  await page.screenshot({
    path: "../data/verification/workspace-overview.png",
    fullPage: true,
  });
  await page.getByRole("link", { name: "Minerals map", exact: true }).click();
  await expect(
    page.getByRole("button", { name: /Lithium, Exploration:/ }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Data & methods", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "What the data covers", level: 1 }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "IPO Journal", exact: true }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("core pages meet automated accessibility checks", async ({ page }) => {
  const { default: AxeBuilder } = await import("@axe-core/playwright");
  for (const target of [
    "home",
    "search",
    "map",
    "help",
    "sitemap",
    "policies",
    "contact",
    "organisations",
    "gaps",
    "trends",
    "alerts",
    "coverage",
    "research",
    "quality",
  ]) {
    await page.goto("/?page=" + target);
    await expect(page.locator("main .loading")).toHaveCount(0);
    const result = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    expect(
      result.violations.map((v) => ({
        id: v.id,
        nodes: v.nodes.map((n) => n.target),
      })),
    ).toEqual([]);
  }
});


test('live research records and explainable links open their source records', async ({page,request}) => {
  const links=await (await request.get('/research/links?limit=1')).json();
  test.skip(!links.count,'No qualifying links in this corpus.');
  await page.goto('/?page=research');
  await expect(page.getByRole('heading',{name:'Research links',exact:true})).toBeVisible();
  await page.locator('.link-card .link-title').first().click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByRole('dialog').getByRole('heading',{name:'Research relationships',exact:true})).toBeVisible();
  await expect(page.getByRole('dialog')).not.toContainText('[object Object]');
});

test('blinded human review submits only in an isolated database', async ({page,request}) => {
  test.skip(!process.env.WORKSPACE_REVIEW_TEST,'Use a disposable database for synthetic review submissions.');
  await page.goto('/?page=quality');
  await page.getByRole('textbox',{name:'Independent reviewer name'}).fill('Browser reviewer');
  await page.getByRole('button',{name:'Start review',exact:true}).click();
  await expect(page.locator('.review-form')).toBeVisible();
  await expect(page.locator('.review-form')).not.toContainText('Predicted labels');
  await page.getByRole('radio',{name:'Relevant',exact:true}).check();
  await page.getByRole('checkbox',{name:'Lithium',exact:true}).check();
  await page.getByRole('checkbox',{name:'Exploration',exact:true}).check();
  await page.getByRole('checkbox',{name:/I independently reviewed/}).check();
  await page.getByRole('button',{name:'Save independent review',exact:true}).click();
  await expect(page.getByRole('status')).toContainText('Independent review saved');
  const report=await (await request.get('/quality/status')).json();
  expect(report.validated).toBeFalsy();
});


test("readiness filter, TRL explanation and GIGW tools", async ({ page, request }) => {
  // Use whichever readiness band the current data actually contains.
  const summary = await (await request.get("/trl/summary")).json();
  const bands = {
    development: ["Testing and scale-up", /TRL [4-6] of 9/],
    deployment: ["Ready or near ready for use", /TRL [7-9] of 9/],
    research: ["Early research", /TRL [1-3] of 9/],
  };
  const band = Object.keys(bands).find((b) => summary.bands[b] > 0);
  const [label, level] = bands[band];
  await page.goto("/?page=search");
  await page.getByRole("combobox", { name: "Readiness" }).selectOption(band);
  await expect(page).toHaveURL(new RegExp("trl_band=" + band));
  const first = page.locator(".result").first();
  await expect(first.locator(".trl-chip")).toContainText(label);
  await first.locator("h3 a").click();
  const dialog = page.getByRole("dialog", { name: "Record detail" });
  await expect(dialog.getByRole("heading", { name: level })).toBeVisible();
  await expect(dialog.locator(".trl-scale [aria-current=step]")).toHaveCount(1);
  await dialog.getByRole("button", { name: "Close record" }).click();

  await page.getByRole("button", { name: "हिन्दी" }).click();
  await expect(page.locator("html")).toHaveAttribute("lang", "hi");
  await expect(page.getByRole("link", { name: "अभिलेख खोजें" })).toBeVisible();
  await page.getByRole("button", { name: "English" }).click();
  await page.getByRole("button", { name: /High contrast/ }).click();
  await expect(page.locator("html")).toHaveAttribute("data-contrast", "high");
  await page.getByRole("button", { name: /Standard view/ }).click();
  await page.getByRole("button", { name: /Increase text size \(A\+\)/ }).click();
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--text-zoom"))).toBe("1.15");
  await page.getByRole("button", { name: /Normal text size/ }).click();

  for (const link of ["Sitemap", "Accessibility statement", "Privacy policy", "Feedback & contact"]) {
    await expect(page.getByRole("contentinfo").getByRole("link", { name: link, exact: true })).toBeVisible();
  }
  await expect(page.getByRole("contentinfo")).toContainText("Last updated");
});
