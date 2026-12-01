// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { expect, test, type Page, type Response } from "@playwright/test";
import { readFile } from "node:fs/promises";

const resumeFixture = "public/fixtures/maya-chen-resume.pdf";
const firstJobFixture = "public/fixtures/frontend-engineer.pdf";
const secondJobFixture = "public/fixtures/design-systems-engineer.pdf";

async function uploadPdf(
  page: Page,
  input: { kind: "resume" | "job"; name: string; path: string; replace?: boolean },
  onCreated: () => void,
) {
  await page.getByRole("button", { name: "Add sources" }).click();
  const dialog = page.getByRole("dialog", { name: "Add sources" });
  if (input.kind === "job") await dialog.getByLabel("Document type").selectOption("job");
  await dialog.getByLabel("PDF file").setInputFiles({
    name: input.name,
    mimeType: "application/pdf",
    buffer: await readFile(input.path),
  });
  if (input.replace) {
    await dialog.getByLabel(/Replace the active resume/).check();
  }
  await dialog.getByRole("button", { name: "Add PDF" }).click();
  const row = page.locator(".source-row").filter({ hasText: input.name });
  await expect(row).toBeVisible();
  onCreated();
  await expect(row.locator(".status-ready")).toHaveText("Ready", { timeout: 150_000 });
}

async function ask(page: Page, question: string) {
  const startedAt = performance.now();
  const responsePromise = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === "POST" && /\/turns$/.test(url.pathname);
  });
  await page.getByRole("textbox", { name: "Ask a question" }).fill(question);
  await page.getByRole("button", { name: "Send question" }).click();
  const response = await responsePromise;
  if (response.status() !== 200) {
    const url = new URL(response.url());
    const safePath = url.pathname.replace(
      /\/api\/v1\/conversations\/[^/]+\/turns$/,
      "/api/v1/conversations/[id]/turns",
    );
    const errorCode = await safeErrorCode(response);
    throw new Error(
      `Turn request failed: method=POST url=${url.origin}${safePath} status=${response.status()} error_code=${errorCode}`,
    );
  }
  expect(response.status()).toBe(200);
  const result = await response.json() as {
    turns: Array<{
      sourceVersionIds: string[];
      model: string | null;
      inputTokens: number | null;
      outputTokens: number | null;
      cachedTokens: number | null;
      latencyMs: number | null;
    }>;
  };
  const latest = result.turns.at(-1);
  if (!latest) throw new Error("The live response contained no completed turn.");
  expect(latest.model).toBeTruthy();
  expect(latest.inputTokens).toBeGreaterThan(0);
  expect(latest.outputTokens).toBeGreaterThan(0);
  expect(latest.latencyMs).toBeGreaterThan(0);
  const browserElapsedMs = Math.round(performance.now() - startedAt);
  console.info(
    `live_turn model=${latest.model} provider_latency_ms=${latest.latencyMs} browser_elapsed_ms=${browserElapsedMs} input_tokens=${latest.inputTokens} output_tokens=${latest.outputTokens} cached_tokens=${latest.cachedTokens ?? "unavailable"}`,
  );
  return { ...result, browserElapsedMs };
}

async function safeErrorCode(response: { json: () => Promise<unknown> }) {
  try {
    const body = await response.json() as { error?: { code?: unknown } };
    const code = body.error?.code ?? (body as { code?: unknown }).code;
    return typeof code === "string" && /^[a-z0-9_]{1,64}$/.test(code)
      ? code
      : "unavailable";
  } catch {
    return "unavailable";
  }
}

async function safeXmlErrorCode(response: Response) {
  const contentType = response.headers()["content-type"]?.split(";")[0] ?? "";
  if (!contentType.includes("xml")) return "unavailable";
  try {
    const body = await response.text();
    const code = /<Code>([A-Za-z0-9_]{1,64})<\/Code>/i.exec(body)?.[1];
    return code ? code.toLowerCase() : "unavailable";
  } catch {
    return "unavailable";
  }
}

test("unauthenticated workspace request reaches the backend through the live proxy", async ({ request }) => {
  const response = await request.get("/api/backend/api/v1/workspace");
  const code = await safeErrorCode(response);
  const url = new URL(response.url());
  const diagnostic = `Workspace proxy: method=GET url=${url.origin}${url.pathname} status=${response.status()} error_code=${code}`;

  expect(response.status(), diagnostic).toBe(401);
  expect(code, diagnostic).toBe("authentication_required");
});

test("live sign-in button submits its form", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in to CareerLensAI" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign in" })).toHaveAttribute("type", "submit");
});

test("sign-in, PDF processing, grounded turns, citations, and source cleanup", async ({ page }) => {
  const email = process.env.CAREERLENS_TEST_EMAIL;
  const password = process.env.CAREERLENS_TEST_PASSWORD;
  test.skip(!email || !password, "Run scripts/run-live-e2e.ps1 to enter test credentials securely.");

  const suffix = Date.now().toString(36);
  const resumeName = `Synthetic resume ${suffix}.pdf`;
  const replacementName = `Synthetic replacement ${suffix}.pdf`;
  const firstJobName = `Synthetic frontend role ${suffix}.pdf`;
  const secondJobName = `Synthetic design role ${suffix}.pdf`;
  const createdSources: string[] = [];
  let previewName: string | undefined;

  await page.goto("/");
  const emailField = page.getByLabel("Email");
  const passwordField = page.getByLabel("Password");
  let signInPostStarted = false;
  let signInRequestSource = "none";
  let signInTransportCategory = "none";
  let signInPostStatus: number | undefined;
  let signInPostFailure: Response | undefined;
  page.on("request", (request) => {
    if (request.method() !== "POST") return;
    signInPostStarted = true;
    try {
      const path = new URL(request.url()).pathname;
      signInRequestSource = path === "/auth/v1/token"
        ? "supabase_auth"
        : path.startsWith("/api/backend/")
          ? "same_origin_proxy"
          : "other_post";
    } catch {
      signInRequestSource = "unparseable_post";
    }
  });
  page.on("requestfailed", (request) => {
    if (request.method() !== "POST") return;
    const errorText = request.failure()?.errorText ?? "";
    signInTransportCategory = /^net::ERR_[A-Z0-9_]{1,64}$/.test(errorText)
      ? errorText.slice("net::ERR_".length).toLowerCase()
      : "request_failed";
  });
  page.on("response", (response) => {
    if (response.request().method() === "POST") {
      signInPostStatus = response.status();
      if (!response.ok()) signInPostFailure = response;
    }
  });
  try {
    await emailField.fill(email!);
    await passwordField.fill(password!);
    const workspaceResponse = page.waitForResponse((response) => (
      response.request().method() === "GET" && new URL(response.url()).pathname.endsWith("/api/v1/workspace")
    ));
    await page.getByRole("button", { name: "Sign in" }).click();
    let response: Response;
    try {
      response = await workspaceResponse;
    } catch {
      const authCode = signInPostFailure
        ? await safeErrorCode(signInPostFailure)
        : "unavailable";
      throw new Error(
        `Workspace request was not emitted after sign-in: sign_in_post_started=${signInPostStarted} sign_in_source=${signInRequestSource} sign_in_post_status=${signInPostStatus ?? "unavailable"} sign_in_error_code=${authCode} transport=${signInTransportCategory}`,
      );
    }
    const code = response.status() === 200 ? "none" : await safeErrorCode(response);
    const responseUrl = new URL(response.url());
    const diagnostic = `Workspace initialization: method=${response.request().method()} url=${responseUrl.origin}${responseUrl.pathname} status=${response.status()} error_code=${code}`;
    expect(response.status(), diagnostic).toBe(200);
    await expect(page.getByRole("main", { name: "Conversation" })).toBeVisible();
    await expect(page.locator(".workspace")).toHaveAttribute("data-workspace-loaded", "true");
  } finally {
    if (await emailField.count()) await emailField.fill("");
    if (await passwordField.count()) await passwordField.fill("");
  }

  const existingSources = page.locator(".source-row");
  const existingSourceRows = await existingSources.allTextContents();
  const syntheticFixtureSources = existingSourceRows.filter((row) => (
    /Synthetic (?:resume|replacement|frontend role|design role) [a-z0-9]+\.pdf/.test(row)
  )).length;
  console.info(
    `live_workspace_sources=${existingSourceRows.length} synthetic_fixture_sources=${syntheticFixtureSources}`,
  );
  if (
    process.env.CAREERLENS_CLEAN_INTERRUPTED_FIXTURES === "1" &&
    existingSourceRows.length > 0
  ) {
    const names = existingSourceRows.map((row) => (
      row.match(/Synthetic (?:resume|replacement|frontend role|design role) [a-z0-9]+\.pdf/)?.[0]
    ));
    if (
      names.length < 1 ||
      names.length > 3 ||
      names.some((name) => !name) ||
      syntheticFixtureSources !== existingSourceRows.length
    ) {
      throw new Error("Refusing orphan cleanup because workspace sources are not test fixtures.");
    }
    const cleanupPlan: Array<{ name: string; action: string }> = [];
    for (const name of names) {
      if (!name) throw new Error("Refusing orphan cleanup because a fixture name was unavailable.");
      const row = existingSources.filter({ hasText: name });
      if ((await row.count()) !== 1) {
        throw new Error(
          "Refusing orphan cleanup because a fixture name does not identify exactly one source.",
        );
      }
      const actionLabels = [
        `Remove all versions of ${name}`,
        `Retry cleanup ${name}`,
        `Remove failed version ${name}`,
      ];
      const availableActions = await Promise.all(
        actionLabels.map((action) => row.getByRole("button", { name: action }).count()),
      );
      const actions = actionLabels.filter((_, index) => availableActions[index] === 1);
      if (actions.length !== 1) {
        throw new Error("Refusing orphan cleanup because a fixture has no unique cleanup action.");
      }
      const action = actions[0];
      if (!action) throw new Error("Refusing orphan cleanup because an action was unavailable.");
      cleanupPlan.push({ name, action });
    }
    for (const { name, action } of cleanupPlan) {
      const row = existingSources.filter({ hasText: name });
      await page.getByRole("button", { name: action }).click();
      await expect(row).toHaveCount(0);
    }
  }
  test.skip(
    await existingSources.count() > 0,
    "Use the dedicated, empty test workspace; the live journey never replaces existing sources.",
  );

  try {
    await uploadPdf(page, { kind: "resume", name: resumeName, path: resumeFixture }, () => createdSources.push(resumeName));
    await uploadPdf(page, { kind: "job", name: firstJobName, path: firstJobFixture }, () => createdSources.push(firstJobName));
    await uploadPdf(page, { kind: "job", name: secondJobName, path: secondJobFixture }, () => createdSources.push(secondJobName));

    const first = await ask(page, "Compare selected roles and show the evidence for each one.");
    expect(first.turns[0]?.sourceVersionIds).toHaveLength(3);
    const firstCitation = page.locator(".chat-answer .citation").first();
    const citationLabel = await firstCitation.getAttribute("aria-label");
    if (!citationLabel) throw new Error("The first citation has no accessible label.");
    previewName = citationLabel.replace(/, version \d+, page \d+$/, "");
    await expect(firstCitation).toBeVisible();
    const appOrigin = new URL(page.url()).origin;
    const previewResponsePromise = page.waitForResponse((response) => {
      const request = response.request();
      if (request.resourceType() !== "document" || request.frame() === page.mainFrame()) return false;
      try {
        return new URL(response.url()).origin !== appOrigin;
      } catch {
        return false;
      }
    });
    await firstCitation.click();
    const previewResponse = await previewResponsePromise;
    if (!previewResponse.ok()) {
      const previewUrl = new URL(previewResponse.url());
      const errorCode = await safeXmlErrorCode(previewResponse);
      const contentType = previewResponse.headers()["content-type"]?.split(";")[0] ?? "unavailable";
      throw new Error(
        `Private source preview failed: status=${previewResponse.status()} origin=${previewUrl.origin} content_type=${contentType} error_code=${errorCode}`,
      );
    }
    const preview = page.getByRole("dialog", { name: previewName });
    const previewUrl = await preview.locator("iframe").getAttribute("src");
    if (!previewUrl || !/^https?:\/\//i.test(previewUrl)) {
      throw new Error("The private source preview URL was not valid.");
    }
    await preview.getByRole("button", { name: "Close" }).press("Escape");

    await page.getByRole("checkbox", { name: secondJobName }).uncheck();
    const second = await ask(page, "What interview examples should I prepare from my selected documents?");
    expect(second.turns[0]?.sourceVersionIds).toEqual(first.turns[0]?.sourceVersionIds);
    expect(second.turns[1]?.sourceVersionIds).toHaveLength(2);
    await expect(firstCitation).toBeVisible();

    await uploadPdf(page, {
      kind: "resume",
      name: replacementName,
      path: resumeFixture,
      replace: true,
    }, () => createdSources.push(replacementName));
    const third = await ask(page, "Assess my fit using the current resume and selected role.");
    expect(third.turns[0]?.sourceVersionIds).toEqual(first.turns[0]?.sourceVersionIds);
    expect(third.turns[1]?.sourceVersionIds).toEqual(second.turns[1]?.sourceVersionIds);
    expect(third.turns[2]?.sourceVersionIds).toHaveLength(2);
    expect(third.turns[2]?.sourceVersionIds).not.toContain(third.turns[0]?.sourceVersionIds[0]);
  } finally {
    if (previewName) {
      const closePreview = page
        .getByRole("dialog", { name: previewName })
        .getByRole("button", { name: "Close" });
      if (await closePreview.count()) await closePreview.click();
    }
    for (const name of createdSources.reverse()) {
      const remove = page.getByRole("button", { name: `Remove all versions of ${name}` });
      if (await remove.count()) {
        const row = page.locator(".source-row").filter({ hasText: name });
        await remove.click();
        await expect(row).toHaveCount(0);
      }
    }
  }
});
