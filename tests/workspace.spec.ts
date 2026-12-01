// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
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
  await expect(page.getByText(/Select up to 40 job descriptions/)).toBeVisible();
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

test("keeps historical citation references when a document is removed", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: "Assess my fit" }).click();
  await expect(page.getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Remove all versions of Frontend Engineer" }).click();
  await page.getByRole("button", { name: "New chat", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Your next move starts here." })).toBeVisible();
  await page.getByRole("button", { name: /Assess my fit.*Frontend Engineer/i }).click();
  await expect(page.getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
  await expect(page.locator(".citation-unavailable").filter({ hasText: /Frontend Engineer.*unavailable/ }).first()).toBeVisible();
});

test("removing a failed resume replacement preserves the active resume", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.locator(".mock-menu summary").click();
  await page.getByRole("button", { name: "Simulate next processing failure" }).click();
  await page.getByRole("button", { name: "Add sources" }).click();
  const dialog = page.getByRole("dialog", { name: "Add sources" });
  await dialog.getByLabel("PDF file").setInputFiles({
    name: "Failed replacement.pdf",
    mimeType: "application/pdf",
    buffer: await readFile("public/fixtures/maya-chen-resume.pdf"),
  });
  await dialog.getByRole("checkbox", { name: /Replace the active resume/ }).check();
  await dialog.getByRole("button", { name: "Add PDF" }).click();

  const failedRow = page.locator(".source-row").filter({ hasText: "Failed replacement.pdf" });
  await expect(failedRow.getByText("Failed", { exact: true })).toBeVisible();
  await failedRow.getByRole("button", { name: "Remove failed version Failed replacement.pdf" }).click();

  await expect(failedRow).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Preview Maya Chen.*Resume/ })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Ask a question" })).toBeEnabled();
});

test("retries a failed send with a new ID after job selection changes", async ({ page }) => {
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
  await page.getByRole("checkbox", { name: "Design Systems Engineer" }).check();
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
  await expect(page.getByRole("checkbox", { name: "Local job.pdf" })).not.toBeChecked();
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
  await page.getByRole("button", { name: "Collapse sources" }).click();
  await page.screenshot({ path: "artifacts/screenshots/desktop-sidebar-collapsed.png", caret: "initial" });
  await page.locator(".conversation-header").getByRole("button", { name: /Manage sources/ }).click();
  await expect(page.getByRole("complementary", { name: "Sources" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Frontend Engineer" })).toBeFocused();
  await page.screenshot({ path: "artifacts/screenshots/desktop-source-rail.png", caret: "initial" });

  await page.getByRole("button", { name: "Assess my fit" }).click();
  await expect(page.getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
  await page.screenshot({ path: "artifacts/screenshots/desktop-fit.png", caret: "initial" });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: "artifacts/screenshots/mobile-fit.png", caret: "initial" });
  await page.locator(".conversation-header").getByRole("button", { name: /Manage sources/ }).click();
  await expect(page.getByRole("dialog", { name: "Sources" })).toBeVisible();
  await page.screenshot({ path: "artifacts/screenshots/mobile-sources.png", caret: "initial" });
  await page.getByRole("button", { name: "Close" }).press("Escape");
});

test("source header control expands the existing desktop rail and focuses selection", async ({ page }) => {
  const trigger = page.locator(".conversation-header").getByRole("button", { name: /Manage sources/ });
  const sidebar = page.getByRole("complementary", { name: "Sources" });
  await trigger.click();
  await expect(sidebar).toBeVisible();
  await expect(sidebar.getByRole("button", { name: "Add sources" })).toBeFocused();

  await page.getByRole("button", { name: "Load sample documents" }).click();
  await trigger.click();
  await expect(page.getByRole("checkbox", { name: "Frontend Engineer" })).toBeFocused();
  await page.getByRole("button", { name: "Collapse sources" }).click();
  await expect(sidebar).toBeHidden();
  await expect(page.getByRole("link", { name: "Source code on GitHub" })).toBeVisible();
  const summary = page.getByRole("list", { name: "Selected sources" });
  await expect(summary.getByText(/Maya Chen.*version 1/)).toBeVisible();
  await expect(summary.getByText(/Frontend Engineer.*version 1/)).toBeVisible();

  await trigger.click();
  await expect(sidebar).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Frontend Engineer" })).toBeFocused();
  await expect(page.getByRole("checkbox", { name: "Frontend Engineer" })).toBeChecked();
});

test("composer source count opens the existing desktop rail and changes draft sources", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: "Collapse sources" }).click();
  const opener = page.locator(".composer-context").getByRole("button", { name: /Manage sources/ });
  await opener.click();
  await expect(page.getByRole("complementary", { name: "Sources" })).toBeVisible();
  const frontend = page.getByRole("checkbox", { name: "Frontend Engineer" });
  await expect(frontend).toBeFocused();
  await frontend.uncheck();
  await page.getByRole("checkbox", { name: "Design Systems Engineer" }).check();
  const summary = page.getByRole("list", { name: "Selected sources" });
  await expect(summary.getByText(/Design Systems Engineer.*version 1/)).toBeVisible();
  await expect(summary.getByText(/Frontend Engineer.*version 1/)).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "New conversation" })).toBeVisible();
});

test("always includes a ready resume and permits a resume-only conversation", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("checkbox", { name: "Frontend Engineer" }).uncheck();
  const composerScope = page.locator(".composer-context").getByRole("button", { name: /Manage sources/ });
  await expect(composerScope).toContainText("1 resume + 0 job descriptions");
  await expect(page.getByRole("textbox", { name: "Ask a question" })).toBeEnabled();

  await composerScope.click();
  const sidebar = page.getByRole("complementary", { name: "Sources" });
  await expect(sidebar.getByText("Always included", { exact: true })).toBeVisible();
  await expect(sidebar.getByRole("checkbox", { name: /Maya Chen.*Resume/ })).toHaveCount(0);
  await expect(sidebar.getByRole("checkbox", { name: "Frontend Engineer" })).not.toBeChecked();

  const draft = "What experience should I highlight?";
  await page.getByRole("textbox", { name: "Ask a question" }).fill(draft);
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByRole("heading", { name: "Highlights from the sample resume" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Conversation messages" }).getByText(draft)).toBeVisible();

  await page.getByRole("textbox", { name: "Ask a question" }).fill("Assess my fit");
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByRole("heading", { name: "Select a resume and a job description" })).toBeVisible();
  await expect(page.getByText(/Start a new chat/)).toHaveCount(0);
});

test("blocks new inference after the active resume is deleted", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: /Remove all versions of Maya Chen/ }).click();
  await expect(page.getByRole("textbox", { name: "Ask a question" })).toBeDisabled();
  await expect(page.locator(".composer-context")).toContainText("Resume required + 1 job description");
  await expect(page.locator(".composer-context")).toContainText("Add a ready resume to enable chat.");
  await page.locator(".composer-context").getByRole("button", { name: /Manage sources/ }).click();
  await expect(page.getByRole("complementary", { name: "Sources" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Frontend Engineer" })).toBeFocused();
});

test("mobile source controls use the Sources drawer and restore focus to each trigger", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Load sample documents" }).click();
  const headerTrigger = page.locator(".conversation-header").getByRole("button", { name: /Manage sources/ });
  await headerTrigger.click();
  const drawer = page.getByRole("dialog", { name: "Sources" });
  await expect(drawer).toBeVisible();
  await expect(drawer.getByText("Always included", { exact: true })).toBeVisible();
  await expect(drawer.getByRole("checkbox", { name: /Maya Chen.*Resume/ })).toHaveCount(0);
  await expect(page.locator(".composer-context")).toContainText("1 resume + 1 job description");
  const designRole = drawer.getByRole("checkbox", { name: "Design Systems Engineer" });
  await designRole.press("Space");
  await expect(designRole).toBeChecked();
  await designRole.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(headerTrigger).toBeFocused();

  const opener = page.locator(".composer-context").getByRole("button", { name: /Manage sources/ });
  await opener.click();
  await expect(drawer).toBeVisible();
  await expect(drawer.getByRole("checkbox", { name: "Frontend Engineer" })).toBeFocused();
  await drawer.getByRole("checkbox", { name: "Frontend Engineer" }).uncheck();
  await drawer.getByRole("button", { name: "Close" }).click();
  await expect(opener).toBeFocused();

  const mobileSummary = page.locator(".context-disclosure");
  await expect(mobileSummary.locator("summary")).toContainText("1 job description");
  await mobileSummary.locator("summary").click();
  await expect(mobileSummary.getByRole("list", { name: "Selected sources" }).getByText(/Design Systems Engineer/)).toBeVisible();
  await expect(mobileSummary.getByRole("list", { name: "Selected sources" }).getByText(/Frontend Engineer/)).toHaveCount(0);
});

test("changes job sources within a conversation while retaining its history and citations", async ({ page }) => {
  await page.getByRole("button", { name: "Load sample documents" }).click();
  await page.getByRole("button", { name: "Assess my fit" }).click();
  const title = page.getByRole("heading", { name: "Assess my fit for Frontend Engineer", exact: true });
  await expect(title).toBeVisible();
  await expect(page.getByRole("region", { name: "Conversation messages" }).locator(".chat-turn")).toHaveCount(1);
  await page.getByRole("checkbox", { name: "Frontend Engineer" }).uncheck();
  await page.getByRole("checkbox", { name: "Design Systems Engineer" }).check();
  await expect(page.locator(".composer-context")).toContainText("1 resume + 1 job description");
  await expect(title).toBeVisible();

  await page.getByRole("textbox", { name: "Ask a question" }).fill("Assess my fit");
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByRole("heading", { name: "Fit for Design Systems Engineer", exact: true })).toBeVisible();
  const turns = page.getByRole("region", { name: "Conversation messages" }).locator(".chat-turn");
  await expect(turns).toHaveCount(2);
  await expect(page.getByRole("region", { name: "Conversation history" }).getByRole("listitem")).toHaveCount(1);
  await expect(turns.nth(0).getByRole("heading", { name: "Fit for Frontend Engineer", exact: true })).toBeVisible();
  const oldCitation = turns.nth(0).getByRole("button", { name: /Frontend Engineer, version 1, page 1/ }).first();
  await oldCitation.click();
  await expect(page.getByRole("dialog", { name: "Frontend Engineer" })).toBeVisible();
  await page.getByRole("dialog", { name: "Frontend Engineer" }).getByRole("button", { name: "Close" }).click();
});

test("shows the exact GitHub source link and AGPL-3.0 license at desktop and mobile widths", async ({ page }) => {
  const sourceLink = page.getByRole("link", { name: "Source code on GitHub" });
  await expect(sourceLink).toBeVisible();
  await expect(sourceLink).toHaveAttribute("href", "https://github.com/akashWhoCodes/CareerLensAI");
  await expect(page.getByText("Source code", { exact: true })).toBeVisible();
  await page.getByText("Mock mode", { exact: true }).click();
  await expect(page.getByRole("link", { name: "AGPL-3.0" })).toHaveAttribute("href", /LICENSE$/);

  await page.setViewportSize({ width: 390, height: 844 });
  await expect(sourceLink).toBeVisible();
  await expect(sourceLink).toHaveAttribute("href", "https://github.com/akashWhoCodes/CareerLensAI");
  await expect(page.getByText("Source code", { exact: true })).toBeHidden();
});

test("keeps the mobile composer compact while the full transcript scrolls above it", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Load sample documents" }).click();
  const composer = page.locator(".composer-area");
  await expect(composer).toBeVisible();
  await expect(composer.getByRole("button", { name: "Prepare an interview follow-up" })).toHaveCount(0);

  for (let turn = 1; turn <= 4; turn += 1) {
    const question = `How should I prepare for interview round ${turn}?`;
    await page.getByRole("textbox", { name: "Ask a question" }).fill(question);
    await page.getByRole("button", { name: "Send question" }).click();
    await expect(page.getByRole("region", { name: "Conversation messages" }).locator(".chat-turn")).toHaveCount(turn);
    if (turn === 1) await expect(page.getByText("Suggested follow-up", { exact: true })).toBeVisible();
  }

  const scroll = page.locator(".conversation-scroll");
  await expect.poll(() => scroll.evaluate((element) => element.scrollHeight > element.clientHeight)).toBe(true);
  await scroll.evaluate((element) => { element.scrollTop = element.scrollHeight; });
  const lastTurn = page.getByRole("region", { name: "Conversation messages" }).locator(".chat-turn").last();
  await expect.poll(() => lastTurn.evaluate((element) => {
    const composerTop = document.querySelector(".composer-area")!.getBoundingClientRect().top;
    return element.getBoundingClientRect().bottom <= composerTop;
  })).toBe(true);
  await expect(composer).toBeInViewport();
  await expect(composer.getByRole("button", { name: "Send question" })).toBeVisible();
  await expect.poll(() => composer.evaluate((element) => element.getBoundingClientRect().height)).toBeLessThan(160);
});

test("preserves historical resume citations after a confirmed replacement", async ({ page }) => {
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
  const context = page.locator(".context-desktop-list");
  await expect(context.getByRole("button", { name: /Replacement resume.pdf.*version 2/ })).toBeVisible();
  const historicalCitation = page.getByRole("region", { name: "Conversation messages" }).locator(".chat-turn").first()
    .getByRole("button", { name: /Maya Chen.*version 1, page/ }).first();
  await historicalCitation.click();
  await expect(page.getByRole("dialog", { name: "Maya Chen – Resume" })).toBeVisible();
});
