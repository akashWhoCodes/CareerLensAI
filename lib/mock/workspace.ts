import { getAnswer } from "./answers";
import { fixtures, getFixture } from "./fixtures";
import type { Conversation, Preview, SourceKind, SourceVersion, Turn } from "./types";

export const MAX_PDF_SIZE = 10 * 1024 * 1024;
export const MAX_QUESTION_LENGTH = 1500;

type SourceEntry = { source: SourceVersion; file?: File; url?: string; processing?: boolean };
type Result<T> = { value: T; error?: never } | { value?: never; error: string };

const wait = (milliseconds: number) => new Promise<void>((resolve) => setTimeout(resolve, milliseconds));

export class MockWorkspace {
  private readonly sources = new Map<string, SourceEntry>();
  private readonly conversations = new Map<string, Conversation>();
  private nextId = 0;
  private resumeVersion = 0;

  private addSource(kind: SourceKind, data: Pick<SourceVersion, "name" | "detail" | "fixture" | "status">, file?: File) {
    const source: SourceVersion = {
      id: `source-${++this.nextId}`,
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

  async loadSamples(): Promise<readonly SourceVersion[]> {
    if (this.listSources().some(({ listed }) => listed)) return [];

    return fixtures.map(({ kind, key, name, detail }) => this.addSource(kind, {
      name, detail, fixture: key, status: "ready",
    }));
  }

  async addFile(kind: SourceKind, file: File, replace: boolean): Promise<Result<SourceVersion>> {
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
      if (resumes.length && !replace) return { error: "Confirm replacing the active resume before continuing." };
    }

    return {
      value: this.addSource(kind, {
        name: file.name,
        detail: kind === "resume" ? "Resume, local PDF" : "Job description, local PDF",
        status: "processing",
      }, file),
    };
  }

  async processSource(id: string, fail = false): Promise<void> {
    const entry = this.sources.get(id);
    if (!entry?.file || entry.processing) return;
    entry.processing = true;
    entry.source = { ...entry.source, status: "processing" };
    await wait(520);
    entry.processing = false;
    if (!entry.source.listed) return;

    if (fail) {
      entry.source = { ...entry.source, status: "failed" };
      return;
    }

    try {
      entry.url = URL.createObjectURL(new Blob([entry.file], { type: "application/pdf" }));
    } catch {
      entry.source = { ...entry.source, status: "failed" };
      return;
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
  }

  async removeSource(id: string): Promise<void> {
    const entry = this.sources.get(id);
    if (!entry) return;
    if (entry.url) URL.revokeObjectURL(entry.url);
    entry.url = undefined;
    entry.file = undefined;
    entry.source = { ...entry.source, listed: false, status: "removed" };
  }

  async previewSource(id: string): Promise<Preview | undefined> {
    const entry = this.sources.get(id);
    if (entry?.source.status !== "ready") return;
    const fixture = getFixture(entry.source.fixture);
    const url = fixture ? `/fixtures/${fixture.key}.pdf` : entry.url;
    if (url) return { source: entry.source, url, pages: fixture?.pages };
  }

  createConversation(): Conversation {
    const conversation: Conversation = {
      id: `chat-${++this.nextId}`, title: "New conversation", turns: [], sourceIds: [],
    };
    this.conversations.set(conversation.id, conversation);
    return conversation;
  }

  listConversations(): Conversation[] {
    return Array.from(this.conversations.values()).filter(({ turns }) => turns.length > 0).reverse();
  }

  readConversation(id: string): Conversation | undefined {
    return this.conversations.get(id);
  }

  async sendTurn(id: string, question: string, selectedIds: readonly string[], fail: boolean): Promise<Result<Conversation>> {
    const conversation = this.readConversation(id);
    const text = question.trim();
    if (!conversation || !text || text.length > MAX_QUESTION_LENGTH) {
      return { error: "Enter a question between 1 and 1,500 characters." };
    }
    const sourceIds = conversation.turns.length ? conversation.sourceIds : [...new Set(selectedIds)];
    const sources = sourceIds.flatMap((sourceId) => {
      const source = this.sources.get(sourceId)?.source;
      return source?.status === "ready" ? [source] : [];
    });
    if (!sources.length || sources.length !== sourceIds.length) {
      return { error: "One or more sources are unavailable. Start a new chat with ready sources." };
    }

    await wait(650);
    if (fail) return { error: "Couldn’t send your question. Your draft is still here." };
    if (sourceIds.some((sourceId) => this.sources.get(sourceId)?.source.status !== "ready")) {
      return { error: "One or more sources are unavailable. Start a new chat with ready sources." };
    }

    const turn: Turn = { question: text, answer: getAnswer(text, sources) };
    const firstTitle = /^assess my fit$/i.test(text) && turn.answer.kind === "fit"
      ? `Assess my fit for ${turn.answer.heading.replace("Fit for ", "")}`
      : text;
    const updated = {
      ...conversation,
      title: conversation.turns.length ? conversation.title : firstTitle,
      sourceIds,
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
