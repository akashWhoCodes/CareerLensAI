// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { expect, test, type Page } from "@playwright/test";

async function layoutMetrics(page: Page) {
  return page.evaluate(() => {
    const rect = (selector: string) => {
      const element = document.querySelector<HTMLElement>(selector);
      if (!element) return null;
      const bounds = element.getBoundingClientRect();
      return {
        top: Math.round(bounds.top),
        bottom: Math.round(bounds.bottom),
        height: Math.round(bounds.height),
        scrollHeight: element.scrollHeight,
        clientHeight: element.clientHeight,
        overflowY: getComputedStyle(element).overflowY,
      };
    };
    return {
      viewport: { width: innerWidth, height: innerHeight, scrollY },
      document: {
        height: document.documentElement.scrollHeight,
        clientHeight: document.documentElement.clientHeight,
        width: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
      },
      workspace: rect(".workspace"),
      header: rect(".workspace-header"),
      sources: rect(".source-panel"),
      transcript: rect(".conversation-scroll"),
      context: rect(".context-bar"),
      conversation: rect(".conversation"),
      composer: rect(".composer"),
    };
  });
}

async function expectViewportFit(page: Page) {
  const metrics = await layoutMetrics(page);
  expect(metrics.document.height).toBeLessThanOrEqual(metrics.document.clientHeight + 1);
  expect(metrics.document.width).toBeLessThanOrEqual(metrics.document.clientWidth + 1);
  expect(metrics.viewport.scrollY).toBe(0);
  expect(metrics.workspace?.top).toBe(0);
  expect(metrics.workspace?.bottom).toBe(metrics.viewport.height);
  expect(metrics.header?.top).toBe(0);
  expect(metrics.composer?.bottom).toBeLessThanOrEqual(metrics.viewport.height);
  expect(metrics.conversation!.bottom - metrics.composer!.bottom).toBeLessThanOrEqual(32);
  expect(metrics.context?.overflowY ?? "visible").toBe("visible");
  return metrics;
}

async function sectionInsets(panel: import("@playwright/test").Locator, selectors: string[]) {
  return panel.evaluate((root, innerSelectors) => innerSelectors.map((selector) => {
    const element = root.querySelector<HTMLElement>(selector);
    if (!element) throw new Error(`Missing sidebar element: ${selector}`);
    return element.getBoundingClientRect().left;
  }), selectors);
}

test("Sources sidebar sections share one inset on desktop and mobile", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.getByRole("button", { name: "Load sample documents" }).click();

  const desktopPanel = page.locator('[data-source-panel="desktop"]');
  const desktopInsets = await sectionInsets(desktopPanel, [
    ".source-panel-heading h2",
    ".source-panel-top button",
    ".source-selection-note",
    ".source-groups h3",
    ".chat-history .history-heading h3",
  ]);
  expect(Math.max(...desktopInsets) - Math.min(...desktopInsets)).toBeLessThanOrEqual(1);

  const headingStyles = await desktopPanel.evaluate((panel) => {
    const groupHeading = getComputedStyle(panel.querySelector(".source-groups h3")!);
    const historyHeading = getComputedStyle(panel.querySelector(".history-heading h3")!);
    return [groupHeading.fontSize, groupHeading.lineHeight, historyHeading.fontSize, historyHeading.lineHeight];
  });
  expect(headingStyles[0]).toBe(headingStyles[2]);
  expect(headingStyles[1]).toBe(headingStyles[3]);

  const sourceName = desktopPanel.locator(".source-name").first();
  const sourceDetail = desktopPanel.locator(".source-detail").first();
  await expect(sourceName).toHaveAttribute("title", /Maya Chen/);
  await expect(sourceDetail).toHaveAttribute("title", /version 1/);
  expect(await sourceName.evaluate((element) => getComputedStyle(element).whiteSpace)).toBe("normal");
  expect(await sourceDetail.evaluate((element) => getComputedStyle(element).whiteSpace)).toBe("normal");

  await page.setViewportSize({ width: 390, height: 844 });
  const mobileTrigger = page.getByRole("button", { name: "Open sources" });
  await mobileTrigger.click();
  const mobilePanel = page.locator('[data-source-panel="mobile"]');
  await expect(mobilePanel).toBeVisible();
  const mobileInsets = await sectionInsets(mobilePanel, [
    ".source-panel-top button",
    ".source-selection-note",
    ".source-groups h3",
    ".chat-history .history-heading h3",
  ]);
  expect(Math.max(...mobileInsets) - Math.min(...mobileInsets)).toBeLessThanOrEqual(1);
  await page.keyboard.press("Escape");
  await expect(mobileTrigger).toBeFocused();
});

test("workspace scroll ownership holds through empty, short and long conversations", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  const question = page.getByRole("textbox", { name: "Ask a question" });
  await expect(question).toBeDisabled();
  await expectViewportFit(page);

  await page.getByRole("button", { name: "Load sample documents" }).click();
  await expect(question).toBeEnabled();
  await expectViewportFit(page);
  await question.fill("One-line draft");
  await question.blur();
  await expectViewportFit(page);
  await question.focus();
  await expectViewportFit(page);

  await page.getByRole("button", { name: "Assess my fit" }).click();
  const turns = page.getByRole("region", { name: "Conversation messages" }).locator(".chat-turn");
  await expect(turns).toHaveCount(1);
  await expectViewportFit(page);

  for (let turn = 1; turn <= 3; turn += 1) {
    await question.fill(`What should I prepare for follow-up round ${turn}?`);
    await page.getByRole("button", { name: "Send question" }).click();
    await expect(turns).toHaveCount(turn + 1);
  }

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Collapse sources" }).click();
  await expect(page.locator(".sources-rail")).toBeHidden();
  await expectViewportFit(page);
  await page.getByRole("button", { name: /Manage sources for next message/ }).click();
  await expect(page.getByRole("button", { name: "Collapse sources" })).toBeVisible();

  const viewportCases = [
    { label: "100% desktop", width: 1440, height: 900 },
    { label: "125% effective viewport", width: 1152, height: 720 },
    { label: "150% effective viewport", width: 960, height: 600 },
    { label: "mobile", width: 390, height: 844 },
    { label: "mobile keyboard-height viewport", width: 390, height: 500 },
  ];

  for (const viewport of viewportCases) {
    await test.step(viewport.label, async () => {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      await question.fill("A short follow-up.");
      await question.blur();
      let metrics = await expectViewportFit(page);
      expect(metrics.transcript?.overflowY).toBe("auto");
      await question.focus();
      await question.fill("A multiline follow-up message\nwith a second line\nand another detail\nplus a final note");
      metrics = await expectViewportFit(page);
      expect(metrics.transcript!.scrollHeight).toBeGreaterThan(metrics.transcript!.clientHeight);
      if (viewport.width === 1152) {
        expect(metrics.sources!.scrollHeight).toBeGreaterThan(metrics.sources!.clientHeight);
      }
    });
  }

  const viewportMeta = await page.locator('meta[name="viewport"]').getAttribute("content");
  expect(viewportMeta).toContain("interactive-widget=resizes-content");
  expect(viewportMeta).toContain("viewport-fit=cover");
});
