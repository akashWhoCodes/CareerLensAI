// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { expect, test } from "@playwright/test";
import { LiveWorkspace } from "@/lib/live/workspace";
import { MockWorkspace } from "@/lib/mock/workspace";

test("live workspace uses the ready replacement resume for new turns", async () => {
  const originalFetch = globalThis.fetch;
  const originalResume = {
    id: "original-resume",
    kind: "resume",
    name: "Resume.pdf",
    version: 1,
    status: "ready",
    page_count: 1,
    listed: true,
  };
  const replacementResume = {
    id: "replacement-resume",
    kind: "resume",
    name: "Replacement.pdf",
    version: 2,
    status: "ready",
    page_count: 1,
    listed: true,
  };
  globalThis.fetch = async (input) => {
    const path = String(input);
    if (path.endsWith("/api/v1/workspace")) {
      return Response.json({ sources: [originalResume], conversations: [] });
    }
    if (path.endsWith("/api/v1/sources")) {
      return Response.json({ ...replacementResume, status: "uploading" });
    }
    if (path.endsWith("/api/v1/sources/replacement-resume/process")) {
      return Response.json(replacementResume);
    }
    return new Response(null, { status: 404 });
  };

  const workspace = new LiveWorkspace(async () => "synthetic-access-token");
  try {
    await workspace.initialize();
    const added = await workspace.addFile({
      kind: "resume",
      file: new File(["synthetic PDF"], "Replacement.pdf", { type: "application/pdf" }),
      replaceActiveResume: true,
    });
    expect(added.value?.id).toBe("replacement-resume");

    const processed = await workspace.processSource("replacement-resume");
    expect(processed.value?.status).toBe("ready");
    expect(
      workspace.listSources()
        .filter(({ kind, listed }) => kind === "resume" && listed)
        .map(({ id }) => id),
    ).toEqual(["replacement-resume"]);
  } finally {
    workspace.dispose();
    globalThis.fetch = originalFetch;
  }
});

test("live workspace creates UUIDs when crypto.randomUUID is unavailable", () => {
  const cryptoDescriptor = Object.getOwnPropertyDescriptor(crypto, "randomUUID");
  Object.defineProperty(crypto, "randomUUID", { configurable: true, value: undefined });
  const workspace = new LiveWorkspace(async () => "synthetic-access-token");
  try {
    expect(workspace.createConversation().id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i,
    );
  } finally {
    workspace.dispose();
    if (cryptoDescriptor) Object.defineProperty(crypto, "randomUUID", cryptoDescriptor);
    else Reflect.deleteProperty(crypto, "randomUUID");
  }
});

test("live workspace rejects oversized job selections before making API requests", async () => {
  const originalFetch = globalThis.fetch;
  let requestCount = 0;
  globalThis.fetch = async () => {
    requestCount += 1;
    return Response.json({});
  };
  const workspace = new LiveWorkspace(async () => "synthetic-access-token");
  try {
    const result = await workspace.sendTurn("conversation", {
      clientTurnId: crypto.randomUUID(),
      question: "Assess these jobs.",
      resumeSourceVersionId: "resume",
      jobDescriptionSourceVersionIds: Array.from({ length: 41 }, (_, index) => `job-${index}`),
    });

    expect(result.error).toContain("up to 40 job descriptions");
    expect(requestCount).toBe(0);
  } finally {
    workspace.dispose();
    globalThis.fetch = originalFetch;
  }
});

test("reinitialization replaces account-scoped caches and keeps persisted summaries", async () => {
  const originalFetch = globalThis.fetch;
  let account = "first";
  globalThis.fetch = async () => Response.json({
    sources: [
      {
        id: `${account}-resume`, source_id: `${account}-source`, kind: "resume",
        name: "Synthetic.pdf", version: 1, status: "ready", page_count: 1, listed: true,
      },
      {
        id: `${account}-cleanup`, source_id: `${account}-old-source`, kind: "resume",
        name: "Cleanup.pdf", version: 1, status: "deletion_pending", page_count: 1, listed: false,
      },
    ],
    conversations: [{ id: `${account}-conversation`, title: `${account} summary` }],
  });
  const workspace = new LiveWorkspace(async () => "synthetic-access-token");
  try {
    await workspace.initialize();
    expect(workspace.listConversations().map(({ title }) => title)).toEqual(["first summary"]);
    expect(workspace.listSources().find(({ id }) => id === "first-cleanup")?.status)
      .toBe("cleanup_pending");
    account = "second";
    await workspace.initialize();

    expect(workspace.listSources().map(({ id }) => id)).toEqual([
      "second-resume",
      "second-cleanup",
    ]);
    expect(workspace.listSources().find(({ id }) => id === "first-resume")).toBeUndefined();
    expect(workspace.listConversations().map(({ title }) => title)).toEqual(["second summary"]);
  } finally {
    workspace.dispose();
    globalThis.fetch = originalFetch;
  }
});

test("an in-progress extraction remains processing after a conflict and status refresh", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (input) => {
    const path = String(input);
    if (path.endsWith("/api/v1/workspace")) {
      return Response.json({
        sources: [{
          id: "pending-resume", source_id: "pending-source", kind: "resume",
          name: "Synthetic.pdf", version: 1, status: "extracting", page_count: 1, listed: true,
        }],
        conversations: [],
      });
    }
    if (path.endsWith("/api/v1/sources/pending-resume/process")) {
      return Response.json({ error: { code: "processing_in_progress" } }, { status: 409 });
    }
    if (path.endsWith("/api/v1/sources/pending-resume")) {
      return Response.json({
        id: "pending-resume", source_id: "pending-source", kind: "resume",
        name: "Synthetic.pdf", version: 1, status: "extracting", page_count: 1, listed: true,
      });
    }
    return new Response(null, { status: 404 });
  };
  const workspace = new LiveWorkspace(async () => "synthetic-access-token");
  try {
    await workspace.initialize();
    const result = await workspace.processSource("pending-resume");
    expect(result.error).toBeDefined();
    expect(await workspace.refreshSource("pending-resume")).toMatchObject({
      value: { status: "processing" },
    });
    expect(workspace.listSources()[0]?.status).toBe("processing");
  } finally {
    workspace.dispose();
    globalThis.fetch = originalFetch;
  }
});

test("each turn snapshots its selected sources and requires the active ready resume", async () => {
  const mock = new MockWorkspace();
  try {
    const loaded = await mock.loadSamples();
    const resume = loaded.find(({ kind }) => kind === "resume");
    const jobs = loaded.filter(({ kind }) => kind === "job");
    expect(resume).toBeDefined();
    expect(jobs).toHaveLength(2);

    const chat = mock.createConversation();
    const missingResume = await mock.sendTurn(chat.id, {
      clientTurnId: crypto.randomUUID(),
      question: "What experience should I highlight?",
      resumeSourceVersionId: "missing-resume",
      jobDescriptionSourceVersionIds: [],
    }, { simulateFailure: false });
    expect(missingResume).toHaveProperty("error");

    const resumeOnly = await mock.sendTurn(chat.id, {
      clientTurnId: crypto.randomUUID(),
      question: "What experience should I highlight?",
      resumeSourceVersionId: resume!.id,
      jobDescriptionSourceVersionIds: [],
    }, { simulateFailure: false });
    expect(resumeOnly.value?.turns[0]?.sourceVersionIds).toEqual([resume!.id]);

    const frontendTurn = await mock.sendTurn(chat.id, {
      clientTurnId: crypto.randomUUID(),
      question: "Assess my fit",
      resumeSourceVersionId: resume!.id,
      jobDescriptionSourceVersionIds: [jobs[0]!.id],
    }, { simulateFailure: false });

    const designTurn = await mock.sendTurn(chat.id, {
      clientTurnId: crypto.randomUUID(),
      question: "Assess my fit",
      resumeSourceVersionId: resume!.id,
      jobDescriptionSourceVersionIds: [jobs[1]!.id],
    }, { simulateFailure: false });

    const turns = designTurn.value?.turns;
    expect(frontendTurn.value?.turns[1]?.sourceVersionIds).toEqual([resume!.id, jobs[0]!.id]);
    expect(turns).toHaveLength(3);
    expect(turns?.map(({ sourceVersionIds }) => sourceVersionIds)).toEqual([
      [resume!.id],
      [resume!.id, jobs[0]!.id],
      [resume!.id, jobs[1]!.id],
    ]);
    expect(turns?.[1]?.answer.kind === "fit" && turns[1].answer.assessment.jobVersionId).toBe(jobs[0]!.id);
    expect(turns?.[2]?.answer.kind === "fit" && turns[2].answer.assessment.jobVersionId).toBe(jobs[1]!.id);

    const replacement = await mock.addFile({
      kind: "resume",
      file: new File(["%PDF-1.7 synthetic replacement"], "Replacement.pdf", { type: "application/pdf" }),
      replaceActiveResume: true,
    });
    expect(replacement.value).toBeDefined();
    await mock.processSource(replacement.value!.id);
    const afterReplacement = await mock.sendTurn(chat.id, {
      clientTurnId: crypto.randomUUID(),
      question: "What should I emphasize next?",
      resumeSourceVersionId: replacement.value!.id,
      jobDescriptionSourceVersionIds: [jobs[1]!.id],
    }, { simulateFailure: false });
    expect(afterReplacement.value?.turns.map(({ sourceVersionIds }) => sourceVersionIds)).toEqual([
      [resume!.id],
      [resume!.id, jobs[0]!.id],
      [resume!.id, jobs[1]!.id],
      [replacement.value!.id, jobs[1]!.id],
    ]);
    const priorFit = afterReplacement.value!.turns[1]!.answer;
    expect(priorFit.kind).toBe("fit");
    if (priorFit.kind === "fit") {
      expect(priorFit.assessment.findings[0]?.citations.some(({ sourceId }) => sourceId === resume!.id)).toBe(true);
    }

    await mock.removeSource(replacement.value!.sourceId);
    const missingActiveResume = await mock.sendTurn(chat.id, {
      clientTurnId: crypto.randomUUID(),
      question: "Continue without an active resume",
      resumeSourceVersionId: replacement.value!.id,
      jobDescriptionSourceVersionIds: [],
    }, { simulateFailure: false });
    expect(missingActiveResume).toHaveProperty("error");
  } finally {
    mock.dispose();
  }
});

test("mock workspace rejects a job selection beyond the shared limit", async () => {
  const mock = new MockWorkspace();
  try {
    const sources = await mock.loadSamples();
    const resume = sources.find(({ kind }) => kind === "resume");
    expect(resume).toBeDefined();
    const conversation = mock.createConversation();
    const result = await mock.sendTurn(conversation.id, {
      clientTurnId: crypto.randomUUID(),
      question: "Assess these jobs.",
      resumeSourceVersionId: resume!.id,
      jobDescriptionSourceVersionIds: Array.from({ length: 41 }, (_, index) => `job-${index}`),
    }, { simulateFailure: false });

    expect(result.error).toContain("up to 40 job descriptions");
  } finally {
    mock.dispose();
  }
});
