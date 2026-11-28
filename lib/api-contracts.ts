import type { Conversation, SourceKind, SourceVersion } from "./mock/types";

export type ApiResult<T> = { value: T; error?: never } | { value?: never; error: string };

/** Multipart upload input; the browser File never leaves the mock session today. */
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
  question: string;
  resumeSourceVersionId: string;
  jobDescriptionSourceVersionIds: readonly string[];
}

export type UploadSourceResponse = ApiResult<SourceVersion>;
export type SendTurnResponse = ApiResult<Conversation>;
