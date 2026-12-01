// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { getAnswer } from "./answers";
import { fixtures, getFixture } from "./fixtures";
import type { Conversation, Preview, SourceKind, SourceVersion, Turn } from "./types";
import type { ApiResult, SendTurnRequest, UploadSourceRequest } from "../api-contracts";
import type { WorkspaceAdapter } from "../workspace-adapter";
import { MAX_SELECTED_JOB_DESCRIPTIONS, type WorkspaceSnapshot } from "../workspace-types";

export const MAX_PDF_SIZE = 10 * 1024 * 1024;
export const MAX_QUESTION_LENGTH = 1500;

type SourceEntry = { source: SourceVersion; file?: File; url?: string; processing?: boolean };
const wait = (milliseconds: number) => new Promise<void>((resolve) => setTimeout(resolve, milliseconds));

export class MockWorkspace implements WorkspaceAdapter {
  readonly mode = "mock" as const;
  private readonly sources = new Map<string, SourceEntry>();
  private readonly conversations = new Map<string, Conversation>();
  private readonly turnRequestPayloads = new Map<string, string>();
  private nextId = 0;
  private resumeVersion = 0;

  private addSource(
    kind: SourceKind,
    data: Pick<SourceVersion, "name" | "detail" | "fixture" | "status">,
    file?: File,
    sourceId?: string,
  ) {
    const id = `source-${++this.nextId}`;
    const source: SourceVersion = {
      id,
      sourceId: sourceId ?? id,
      kind,
      version: kind === "resume" ? ++this.resumeVersion : 1,
      listed: true,
      ...data,
    };
    this.sources.set(source.id, { source, file });
    return source;
  }

  listSources(): SourceVersion[] {
    return Array.from(this.sources.values(), ({ source }) => source);
  }

  async refreshSource(id: string): Promise<ApiResult<SourceVersion>> {
    const source = this.sources.get(id)?.source;
    return source ? { value: source } : { error: "This source is unavailable." };
  }

  async loadSamples(): Promise<readonly SourceVersion[]> {
    if (this.listSources().some(({ listed }) => listed)) return [];

    return fixtures.map(({ kind, key, name, detail }) => this.addSource(kind, {
      name, detail, fixture: key, status: "ready",
    }));
  }

  async addFile({ kind, file, replaceActiveResume }: UploadSourceRequest): Promise<ApiResult<SourceVersion>> {
    if (!/\.pdf$/i.test(file.name) || (file.type && file.type !== "application/pdf")) {
      return { error: "Choose a PDF file with a .pdf extension." };
    }
    if (file.size > MAX_PDF_SIZE) return { error: "Choose a PDF that is 10 MB or smaller." };
    try {
      if (await file.slice(0, 5).text() !== "%PDF-") {
        return { error: "This file does not have a valid PDF header. Export it as a PDF and try again." };
      }
    } catch {
      return { error: "This file could not be read. Choose a local copy and try again." };
    }
    if (kind === "resume") {
      const resumes = this.listSources().filter((source) => source.kind === "resume" && source.listed);
      if (resumes.some(({ status }) => status !== "ready")) {
        return { error: "Retry or remove the pending resume before adding another." };
      }
      if (resumes.length && !replaceActiveResume) return { error: "Confirm replacing the active resume before continuing." };
    }

    const activeResume = kind === "resume"
      ? this.listSources().find((source) => source.kind === "resume" && source.listed)
      : undefined;
    return {
      value: this.addSource(kind, {
        name: file.name,
        detail: kind === "resume" ? "Resume, local PDF" : "Job description, local PDF",
        status: "processing",
      }, file, replaceActiveResume ? activeResume?.sourceId : undefined),
    };
  }

  async processSource(id: string, fail = false): Promise<ApiResult<SourceVersion>> {
    const entry = this.sources.get(id);
    if (!entry?.file || entry.processing) {
      return { error: "This source cannot be processed right now." };
    }
    entry.processing = true;
    entry.source = { ...entry.source, status: "processing" };
    await wait(520);
    entry.processing = false;
    if (!entry.source.listed) return { error: "This source is no longer available." };

    if (fail) {
      entry.source = { ...entry.source, status: "failed" };
      return { value: entry.source };
    }

    try {
      entry.url = URL.createObjectURL(new Blob([entry.file], { type: "application/pdf" }));
    } catch {
      entry.source = { ...entry.source, status: "failed" };
      return { value: entry.source };
    }
    entry.file = undefined;
    if (entry.source.kind === "resume") {
      for (const previous of this.sources.values()) {
        if (previous.source.id !== id && previous.source.kind === "resume" && previous.source.listed) {
          previous.source = { ...previous.source, listed: false };
        }
      }
    }
    entry.source = { ...entry.source, status: "ready" };
    return { value: entry.source };
  }

  async removeSource(sourceId: string): Promise<ApiResult<void>> {
    const entries = [...this.sources.values()].filter(
      ({ source }) => source.sourceId === sourceId,
    );
    if (!entries.length) return { error: "This source is no longer available." };
    for (const entry of entries) {
      if (entry.url) URL.revokeObjectURL(entry.url);
      entry.url = undefined;
      entry.file = undefined;
      entry.source = { ...entry.source, listed: false, status: "removed" };
    }
    return { value: undefined };
  }

  async removeFailedSourceVersion(id: string): Promise<ApiResult<void>> {
    const entry = this.sources.get(id);
    if (!entry || entry.source.status !== "failed") {
      return { error: "This failed source version is no longer available." };
    }
    if (entry.url) URL.revokeObjectURL(entry.url);
    entry.url = undefined;
    entry.file = undefined;
    entry.source = { ...entry.source, listed: false, status: "removed" };
    return { value: undefined };
  }

  async previewSource(id: string): Promise<ApiResult<Preview>> {
    const entry = this.sources.get(id);
    if (entry?.source.status !== "ready") {
      return { error: "This source is unavailable." };
    }
    const fixture = getFixture(entry.source.fixture);
    const url = fixture ? `/fixtures/${fixture.key}.pdf` : entry.url;
    if (url) return { value: { source: entry.source, url, pages: fixture?.pages } };
    return { error: "This source is unavailable." };
  }

  createConversation(): Conversation {
    const conversation: Conversation = {
      id: `chat-${++this.nextId}`, title: "New conversation", turns: [],
    };
    this.conversations.set(conversation.id, conversation);
    return conversation;
  }

  listConversations(): Conversation[] {
    return Array.from(this.conversations.values()).filter(({ turns }) => turns.length > 0).reverse();
  }

  async initialize(): Promise<WorkspaceSnapshot> {
    return { sources: this.listSources(), conversations: this.listConversations() };
  }

  async readConversation(id: string): Promise<Conversation | undefined> {
    return this.conversations.get(id);
  }

  async sendTurn(
    id: string,
    request: SendTurnRequest,
    options: { simulateFailure?: boolean } = {},
  ): Promise<ApiResult<Conversation>> {
    const conversation = await this.readConversation(id);
    const fail = options.simulateFailure ?? false;
    const text = request.question.trim();
    if (!conversation || !text || text.length > MAX_QUESTION_LENGTH) {
      return { error: "Enter a question between 1 and 1,500 characters." };
    }
    if (request.jobDescriptionSourceVersionIds.length > MAX_SELECTED_JOB_DESCRIPTIONS) {
      return { error: `Select up to ${MAX_SELECTED_JOB_DESCRIPTIONS} job descriptions for a turn.` };
    }
    const jobIds = [...new Set(request.jobDescriptionSourceVersionIds)];
    const activeResume = this.listSources().find(({ kind, listed, status }) =>
      kind === "resume" && listed && status === "ready");
    if (!activeResume) return { error: "Add and wait for a ready active resume before sending a message." };
    if (request.resumeSourceVersionId !== activeResume.id) {
      return { error: "Use the active ready resume for this message." };
    }
    const listedReadyJob = (id: string) => {
      const source = this.sources.get(id)?.source;
      return source?.kind === "job" && source.listed && source.status === "ready";
    };
    if (jobIds.some((id) => !listedReadyJob(id))) {
      return { error: "One or more selected job descriptions are unavailable. Choose ready sources and try again." };
    }
    const sourceIds = [activeResume.id, ...jobIds];
    const sources = sourceIds.flatMap((sourceId) => {
      const source = this.sources.get(sourceId)?.source;
      return source?.status === "ready" ? [source] : [];
    });
    const resume = sources.find(({ kind }) => kind === "resume");
    if (!resume || resume.id !== request.resumeSourceVersionId) {
      return { error: "Add and wait for a ready active resume before sending a message." };
    }
    if (sources.length !== sourceIds.length) {
      return { error: "One or more source versions are unavailable. Review Sources and try again." };
    }

    const requestKey = JSON.stringify([id, request.clientTurnId]);
    const payload = JSON.stringify([text, activeResume.id, jobIds]);
    const previousPayload = this.turnRequestPayloads.get(requestKey);
    if (previousPayload !== undefined && previousPayload !== payload) {
      return { error: "This request ID was already used with different sources." };
    }
    this.turnRequestPayloads.set(requestKey, payload);

    await wait(650);
    if (fail) return { error: "Couldn’t send your question. Your draft is still here." };
    if (sourceIds.some((sourceId) => this.sources.get(sourceId)?.source.status !== "ready")) {
      return { error: "One or more sources became unavailable. Review Sources and try again." };
    }

    const turn: Turn = { question: text, answer: getAnswer(text, sources), sourceVersionIds: sourceIds };
    const firstTitle = /^assess my fit$/i.test(text) && turn.answer.kind === "fit"
      ? `Assess my fit for ${turn.answer.heading.replace("Fit for ", "")}`
      : text;
    const updated = {
      ...conversation,
      title: conversation.turns.length ? conversation.title : firstTitle,
      turns: [...conversation.turns, turn],
    };
    this.conversations.set(id, updated);
    return { value: updated };
  }

  dispose(): void {
    for (const { url } of this.sources.values()) {
      if (url) URL.revokeObjectURL(url);
    }
  }
}
