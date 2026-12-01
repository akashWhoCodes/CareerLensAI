// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import type { ApiResult, SendTurnRequest, UploadSourceRequest } from "./api-contracts";
import type {
  Conversation,
  Preview,
  SourceVersion,
  WorkspaceSnapshot,
} from "./workspace-types";

export interface WorkspaceAdapter {
  readonly mode: "mock" | "live";
  initialize(): Promise<WorkspaceSnapshot>;
  listSources(): SourceVersion[];
  refreshSource(id: string): Promise<ApiResult<SourceVersion>>;
  listConversations(): Conversation[];
  createConversation(): Conversation;
  readConversation(id: string): Promise<Conversation | undefined>;
  addFile(request: UploadSourceRequest): Promise<ApiResult<SourceVersion>>;
  processSource(id: string, simulateFailure?: boolean): Promise<ApiResult<SourceVersion>>;
  removeSource(sourceId: string): Promise<ApiResult<void>>;
  removeFailedSourceVersion(id: string): Promise<ApiResult<void>>;
  previewSource(id: string): Promise<ApiResult<Preview>>;
  sendTurn(
    id: string,
    request: SendTurnRequest,
    options?: { simulateFailure?: boolean },
  ): Promise<ApiResult<Conversation>>;
  dispose(): void;
}
