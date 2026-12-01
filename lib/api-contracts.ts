// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import type { Conversation, SourceKind, SourceVersion } from "./workspace-types";

export type ApiResult<T> = { value: T; error?: never } | { value?: never; error: string };

/** Multipart upload input for either workspace adapter. */
export interface UploadSourceRequest {
  kind: SourceKind;
  file: File;
  replaceActiveResume: boolean;
}

/**
 * Every submitted turn names the active ready resume and currently selected jobs.
 * The accepted turn snapshots these versions; later selection changes apply only
 * to later turns. A backend must independently validate the active resume and jobs.
 */
export interface SendTurnRequest {
  clientTurnId: string;
  question: string;
  resumeSourceVersionId: string;
  jobDescriptionSourceVersionIds: readonly string[];
}

export type UploadSourceResponse = ApiResult<SourceVersion>;
export type SendTurnResponse = ApiResult<Conversation>;
