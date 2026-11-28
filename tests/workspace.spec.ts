import { expect, test } from "@playwright/test";
import { mkdir, readFile } from "node:fs/promises";

test.beforeEach(async ({ page }) => {
  await page.goto("/");
});

test("opens an empty two-pane workspace and loads synthetic sources", async ({ page }) => {
  await expect(page.getByRole("heading", { name: "Your next move starts here." })).toBeVisible();
  await expect(page.getByText("Mock mode", { exact: true })).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Sources" })).toBeVisible();
  await expect(page.getByRole("main", { name: "Conversation" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Ask a question" })).toBeDisabled();
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await expect(page.getByRole("checkbox", { name: "Frontend Engineer" })).toBeChecked();
  await expect(page.getByRole("textbox", { name: "Ask a question" })).toBeEnabled();
});

test("accepts a browser PDF and opens its local preview", async ({ page }) => {
  await page.getByRole("button", { name: "Add sources" }).click();
  const dialog = page.getByRole("dialog", { name: "Add sources" });
  await dialog.getByLabel("PDF file").setInputFiles({
    name: "Local resume.pdf", mimeType: "application/pdf",
    buffer: await readFile("public/fixtures/maya-chen-resume.pdf"),
  });
  await dialog.getByRole("button", { name: "Add PDF" }).click();
  const preview = page.getByRole("button", { name: "Preview Local resume.pdf" });
  await preview.click();
  const viewer = page.getByRole("dialog", { name: "Local resume.pdf" });
  await expect(viewer.locator("iframe")).toHaveAttribute("src", /^blob:/);
  await expect(viewer.getByText("Page count unavailable")).toBeVisible();
  await viewer.getByRole("button", { name: "Close" }).click();
  await expect(preview).toBeFocused();
});

test("opens a fit citation at its exact synthetic PDF page", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: "Assess my fit" }).click();
  await expect(page.getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
  for (const label of ["Matched", "Partial", "Not evidenced"]) {
    await expect(page.getByText(label, { exact: true }).first()).toBeVisible();
  }
  const pdf = await page.request.get("/fixtures/maya-chen-resume.pdf");
  expect(pdf.ok()).toBeTruthy();
  expect(pdf.headers()["content-type"]).toContain("application/pdf");
  expect((await pdf.body()).subarray(0, 5).toString()).toBe("%PDF-");
  const citation = page.getByRole("button", { name: /Maya Chen.*page 2/i }).first();
  await citation.click();
  const viewer = page.getByRole("dialog", { name: "Maya Chen – Resume" });
  await expect(viewer.locator("iframe")).toHaveAttribute("src", /maya-chen-resume\.pdf#page=2$/);
  await expect(viewer.getByText("Page 2 of 2")).toBeVisible();
  await viewer.getByRole("button", { name: "Previous page" }).click();
  await expect(viewer.getByText("Page 1 of 2")).toBeVisible();
  await expect(viewer.locator("iframe")).toHaveAttribute("src", /maya-chen-resume\.pdf#page=1$/);
  await viewer.getByText("Read page text").click();
  await expect(viewer.getByText(/Design system components/)).toBeVisible();
  await viewer.getByRole("button", { name: "Close" }).press("Escape");
  await expect(citation).toBeFocused();
});

test("compares selected roles with findings tied to each job version", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("checkbox", { name: "Design Systems Engineer" }).check();
  await page.getByRole("button", { name: "Compare selected roles" }).click();
  const table = page.getByRole("table", { name: "Role comparison" });
  await expect(table.getByRole("rowheader", { name: /Frontend Engineer.*version 1/ })).toBeVisible();
  await expect(table.getByRole("rowheader", { name: /Design Systems Engineer.*version 1/ })).toBeVisible();
});

test("keeps historical context pinned when a document is removed", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: "Assess my fit" }).click();
  await expect(page.getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Remove Frontend Engineer" }).click();
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your next move starts here." })).toBeVisible();
  await page.getByRole("button", { name: /Assess my fit.*Frontend Engineer/i }).click();
  const context = page.getByRole("list", { name: "Pinned sources" });
  await expect(context.getByText(/Frontend Engineer.*version 1.*unavailable/i)).toBeVisible();
  await expect(page.getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
});

test("validates upload and recovers a send failure without duplicating the turn", async ({ page }) => {
  const add = page.getByRole("button", { name: "Add sources" });
  await add.click();
  const dialog = page.getByRole("dialog", { name: "Add sources" });
  await dialog.getByLabel("PDF file").setInputFiles({
    name: "note.txt", mimeType: "text/plain", buffer: Buffer.from("notes"),
  });
  await dialog.getByRole("button", { name: "Add PDF" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Choose a PDF");
  await dialog.getByRole("button", { name: "Close" }).click();
  await expect(add).toBeFocused();
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByText("Mock mode", { exact: true }).click();
  await page.getByRole("button", { name: "Simulate next send failure" }).click();
  const draft = "What interview examples should I prepare?";
  await page.getByRole("textbox", { name: "Ask a question" }).fill(draft);
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByRole("main", { name: "Conversation" }).getByRole("alert")).toContainText("send your question");
  await expect(page.getByRole("textbox", { name: "Ask a question" })).toHaveValue(draft);
  await page.getByRole("button", { name: "Retry send" }).click();
  await expect(page.getByRole("region", { name: "Conversation messages" }).getByText(draft)).toHaveCount(1);
  await expect(page.getByRole("heading", { name: "Interview preparation" })).toBeVisible();
});

test("keeps conversation primary at mobile width and restores drawer focus", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const open = page.getByRole("button", { name: "Open sources" });
  await expect(open).toBeVisible();
  await expect(page.getByRole("complementary", { name: "Sources" })).toBeHidden();
  await open.click();
  const drawer = page.getByRole("dialog", { name: "Sources" });
  await expect(drawer).toBeVisible();
  await drawer.getByRole("button", { name: "Close" }).press("Escape");
  await expect(open).toBeFocused();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("uses a split Sources rail from 1024px and a drawer below it", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await expect(page.getByRole("complementary", { name: "Sources" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open sources" })).toBeHidden();

  await page.setViewportSize({ width: 1023, height: 800 });
  await expect(page.getByRole("complementary", { name: "Sources" })).toBeHidden();
  await expect(page.getByRole("button", { name: "Open sources" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(1023);
});

test("contains horizontal scrolling within the comparison table at 320px", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: "Open sources" }).click();
  const drawer = page.getByRole("dialog", { name: "Sources" });
  await drawer.getByRole("checkbox", { name: "Design Systems Engineer" }).check();
  await drawer.getByRole("button", { name: "Close" }).press("Escape");
  await page.getByRole("button", { name: "Compare selected roles" }).click();
  const region = page.getByRole("region", { name: "Scrollable comparison table" });
  await expect(region).toBeVisible();
  await expect(region.evaluate((element) => element.scrollWidth > element.clientWidth)).resolves.toBe(true);
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
});

test("retries failed PDF processing with the original local file", async ({ page }) => {
  await page.getByText("Mock mode", { exact: true }).click();
  await page.getByRole("button", { name: "Simulate next processing failure" }).click();
  await page.getByRole("button", { name: "Add sources", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Add sources" });
  await dialog.getByLabel("Document type").selectOption("job");
  await dialog.getByLabel("PDF file").setInputFiles({
    name: "Local job.pdf", mimeType: "application/pdf",
    buffer: await readFile("public/fixtures/frontend-engineer.pdf"),
  });
  await dialog.getByRole("button", { name: "Add PDF" }).click();
  const retry = page.getByRole("button", { name: "Retry Local job.pdf" });
  await expect(page.getByText("Processing", { exact: true })).toBeVisible();
  await expect(retry).toBeVisible();
  await retry.click();
  await expect(page.getByText("Ready", { exact: true })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Local job.pdf" })).toBeChecked();
  await expect(page.getByRole("button", { name: "Preview Local job.pdf" })).toHaveCount(1);
});

test("captures desktop and mobile review screenshots", async ({ page }) => {
  await mkdir("artifacts/screenshots", { recursive: true });
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.screenshot({ path: "artifacts/screenshots/desktop-welcome.png", caret: "initial" });

  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: "Assess my fit" }).click();
  await expect(page.getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
  await page.screenshot({ path: "artifacts/screenshots/desktop-fit.png", caret: "initial" });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "artifacts/screenshots/mobile-fit.png", caret: "initial" });
  await page.getByRole("button", { name: "Open sources" }).click();
  await expect(page.getByRole("dialog", { name: "Sources" })).toBeVisible();
  await page.screenshot({ path: "artifacts/screenshots/mobile-sources.png", caret: "initial" });
});

test("replaces a resume only after confirmation and preserves its original pinned version", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: "Assess my fit" }).click();
  await expect(page.getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Add sources", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Add sources" });
  await dialog.getByLabel("PDF file").setInputFiles({
    name: "Replacement resume.pdf", mimeType: "application/pdf",
    buffer: await readFile("public/fixtures/maya-chen-resume.pdf"),
  });
  await dialog.getByRole("button", { name: "Add PDF" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Confirm replacing");
  await dialog.getByRole("checkbox", { name: /Replace the active resume/ }).check();
  await dialog.getByRole("button", { name: "Add PDF" }).click();
  await expect(page.getByRole("button", { name: "Preview Replacement resume.pdf" })).toBeVisible();
  const context = page.getByRole("list", { name: "Pinned sources" });
  await context.getByRole("button", { name: /Maya Chen.*version 1/ }).click();
  await expect(page.getByRole("dialog", { name: "Maya Chen – Resume" })).toBeVisible();
});
