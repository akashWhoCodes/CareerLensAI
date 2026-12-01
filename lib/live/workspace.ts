// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import type { ApiResult, SendTurnRequest, UploadSourceRequest } from "../api-contracts";
import { createClientId } from "../client-id";
import type { WorkspaceAdapter } from "../workspace-adapter";
import { MAX_SELECTED_JOB_DESCRIPTIONS } from "../workspace-types";
import type {
  Answer,
  Conversation,
  Preview,
  SourceKind,
  SourceStatus,
  SourceVersion,
  WorkspaceSnapshot,
} from "../workspace-types";

interface ApiSourceVersion {
  id: string;
  source_id: string;
  kind: "resume" | "job_description";
  name: string;
  version: number;
  status: "uploading" | "processing" | "extracting" | "ready" | "failed" | "deleted" | "deletion_pending";
  page_count: number;
  listed: boolean;
}

interface ApiTurn {
  question: string;
  answer: Answer;
  sourceVersionIds: string[];
}

interface ApiConversation {
  id: string;
  title: string;
  turns: ApiTurn[];
}

interface ApiConversationSummary {
  id: string;
  title: string;
}

interface ApiWorkspace {
  sources: ApiSourceVersion[];
  conversations: ApiConversationSummary[];
}

interface ApiErrorBody {
  error?: { code?: string; message?: string };
}

const errorMessages: Record<string, string> = {
  active_resume_required: "Add and wait for a ready active resume before asking a question.",
  stale_resume: "The active resume changed. Review Sources and retry.",
  stale_job_selection: "One or more selected job descriptions are unavailable. Review Sources.",
  turn_in_progress: "Another question is being answered. Wait a moment and retry.",
  identity_provider_unavailable: "Authentication is temporarily unavailable. Please retry.",
  unverifiable_answer: "The answer could not be verified. Please retry.",
  inference_unavailable: "The answer could not be generated. Please retry.",
  source_not_found: "This source is unavailable.",
  invalid_pdf: "This PDF could not be processed. Choose another file and retry.",
  file_too_large: "Choose a PDF that is 10 MB or smaller.",
};

export class LiveWorkspace implements WorkspaceAdapter {
  readonly mode = "live" as const;
  private readonly sources = new Map<string, SourceVersion>();
  private readonly conversations = new Map<string, Conversation>();
  private readonly persistedConversationIds = new Set<string>();
  private readonly processing = new Set<string>();

  constructor(private readonly getAccessToken: () => Promise<string>) {}

  async initialize(): Promise<WorkspaceSnapshot> {
    this.sources.clear();
    this.conversations.clear();
    this.persistedConversationIds.clear();
    const result = await this.request<ApiWorkspace>("api/v1/workspace");
    if (!result.value) throw new Error(result.error);
    const sources = result.value.sources.map((source) => this.mapSource(source));
    const conversations = result.value.conversations.map((conversation) => ({
      ...conversation,
      turns: [],
    }));
    sources.forEach((source) => this.sources.set(source.id, source));
    conversations.forEach((conversation) => {
      this.conversations.set(conversation.id, conversation);
      this.persistedConversationIds.add(conversation.id);
    });
    return { sources, conversations };
  }

  listSources(): SourceVersion[] {
    return [...this.sources.values()];
  }

  listConversations(): Conversation[] {
    return [...this.conversations.values()].filter(({ id }) =>
      this.persistedConversationIds.has(id),
    );
  }

  async refreshSource(id: string): Promise<ApiResult<SourceVersion>> {
    const result = await this.request<ApiSourceVersion>(`api/v1/sources/${id}`);
    if (!result.value) return { error: result.error };
    return { value: this.rememberSource(result.value) };
  }

  createConversation(): Conversation {
    const conversation: Conversation = {
      id: createClientId(),
      title: "New conversation",
      turns: [],
    };
    this.conversations.set(conversation.id, conversation);
    return conversation;
  }

  async readConversation(id: string): Promise<Conversation | undefined> {
    const result = await this.request<ApiConversation>(`api/v1/conversations/${id}`);
    if (!result.value) return undefined;
    const conversation = this.mapConversation(result.value);
    this.conversations.set(id, conversation);
    this.persistedConversationIds.add(id);
    return conversation;
  }

  async addFile({ kind, file, replaceActiveResume }: UploadSourceRequest): Promise<ApiResult<SourceVersion>> {
    const form = new FormData();
    form.set("kind", this.toApiKind(kind));
    form.set("replaceActiveResume", String(replaceActiveResume));
    form.set("file", file, file.name);
    const result = await this.request<ApiSourceVersion>("api/v1/sources", {
      method: "POST",
      body: form,
    });
    if (!result.value) return { error: result.error };
    return { value: this.rememberSource(result.value) };
  }

  async processSource(id: string): Promise<ApiResult<SourceVersion>> {
    if (this.processing.has(id)) {
      return { error: "Document processing is already in progress." };
    }
    this.processing.add(id);
    const current = this.sources.get(id);
    if (current) this.sources.set(id, { ...current, status: "processing" });
    try {
      const result = await this.request<ApiSourceVersion>(`api/v1/sources/${id}/process`, {
        method: "POST",
      });
      if (result.value) return { value: this.rememberSource(result.value) };
      await this.refreshSource(id);
      return { error: result.error };
    } finally {
      this.processing.delete(id);
    }
  }

  async removeSource(sourceId: string): Promise<ApiResult<void>> {
    const result = await this.request<void>(`api/v1/sources/groups/${sourceId}`, {
      method: "DELETE",
    });
    if (result.error) {
      await this.reloadSources();
      return { error: result.error };
    }
    for (const [id, source] of this.sources) {
      if (source.sourceId === sourceId) {
        this.sources.set(id, { ...source, listed: false, status: "removed" });
      }
    }
    return { value: undefined };
  }

  async removeFailedSourceVersion(id: string): Promise<ApiResult<void>> {
    const result = await this.request<void>(`api/v1/sources/versions/${id}`, {
      method: "DELETE",
    });
    if (result.error) {
      await this.reloadSources();
      return { error: result.error };
    }
    this.sources.delete(id);
    return { value: undefined };
  }

  async previewSource(id: string): Promise<ApiResult<Preview>> {
    const source = this.sources.get(id);
    if (!source || source.status !== "ready") return { error: "This source is unavailable." };
    const result = await this.request<{ url: string }>(`api/v1/sources/${id}/preview`);
    if (!result.value) return { error: result.error };
    return { value: { source, url: result.value.url } };
  }

  async sendTurn(
    id: string,
    request: SendTurnRequest,
  ): Promise<ApiResult<Conversation>> {
    if (request.jobDescriptionSourceVersionIds.length > MAX_SELECTED_JOB_DESCRIPTIONS) {
      return { error: `Select up to ${MAX_SELECTED_JOB_DESCRIPTIONS} job descriptions for a turn.` };
    }
    const created = await this.request<ApiConversation>("api/v1/conversations", {
      method: "POST",
      body: JSON.stringify({ id }),
      headers: { "Content-Type": "application/json" },
    });
    if (!created.value) return { error: created.error };
    const result = await this.request<ApiConversation>(`api/v1/conversations/${id}/turns`, {
      method: "POST",
      body: JSON.stringify({
        clientTurnId: request.clientTurnId,
        question: request.question,
        resumeSourceVersionId: request.resumeSourceVersionId,
        jobDescriptionSourceVersionIds: request.jobDescriptionSourceVersionIds,
      }),
      headers: { "Content-Type": "application/json" },
    });
    if (!result.value) return { error: result.error };
    const conversation = this.mapConversation(result.value);
    this.conversations.set(id, conversation);
    this.persistedConversationIds.add(id);
    return { value: conversation };
  }

  dispose(): void {}

  private async reloadSources(): Promise<void> {
    const result = await this.request<ApiWorkspace>("api/v1/workspace");
    if (!result.value) return;
    this.sources.clear();
    result.value.sources.forEach((source) => {
      this.sources.set(source.id, this.mapSource(source));
    });
  }

  private async request<T>(
    path: string,
    init: RequestInit = {},
  ): Promise<ApiResult<T>> {
    try {
      const token = await this.getAccessToken();
      const headers = new Headers(init.headers);
      headers.set("Authorization", `Bearer ${token}`);
      const response = await fetch(`/api/backend/${path}`, {
        ...init,
        headers,
        cache: "no-store",
      });
      if (response.status === 204) return { value: undefined as T };
      const body = await response.json() as T | ApiErrorBody;
      if (!response.ok) {
        const error = body as ApiErrorBody;
        const code = error.error?.code;
        return {
          error: (code && errorMessages[code])
            || error.error?.message
            || "The request could not be completed. Please retry.",
        };
      }
      return { value: body as T };
    } catch {
      return { error: "The service could not be reached. Check your connection and retry." };
    }
  }

  private rememberSource(source: ApiSourceVersion): SourceVersion {
    const mapped = this.mapSource(source);
    if (mapped.kind === "resume" && mapped.status === "ready" && mapped.listed) {
      for (const [id, existing] of this.sources) {
        if (existing.kind === "resume" && existing.status === "ready" && existing.listed) {
          this.sources.set(id, { ...existing, listed: false });
        }
      }
    }
    this.sources.set(mapped.id, mapped);
    return mapped;
  }

  private mapSource(source: ApiSourceVersion): SourceVersion {
    const status: SourceStatus = source.status === "ready"
      ? "ready"
      : source.status === "failed"
        ? "failed"
        : source.status === "deletion_pending"
          ? "cleanup_pending"
          : source.status === "deleted"
          ? "removed"
          : "processing";
    return {
      id: source.id,
      sourceId: source.source_id,
      name: source.name,
      version: source.version,
      kind: source.kind === "job_description" ? "job" : "resume",
      detail: `${source.kind === "job_description" ? "Job description" : "Resume"} PDF, ${source.page_count} ${source.page_count === 1 ? "page" : "pages"}`,
      status,
      listed: source.listed,
    };
  }

  private mapConversation(conversation: ApiConversation): Conversation {
    return {
      id: conversation.id,
      title: conversation.title,
      turns: conversation.turns.map((turn) => ({
        question: turn.question,
        answer: turn.answer,
        sourceVersionIds: turn.sourceVersionIds,
      })),
    };
  }

  private toApiKind(kind: SourceKind): "resume" | "job_description" {
    return kind === "job" ? "job_description" : "resume";
  }
}
