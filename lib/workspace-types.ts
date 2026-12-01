// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
export type SourceKind = "resume" | "job";
export type SourceStatus = "processing" | "ready" | "failed" | "cleanup_pending" | "removed";
export const MAX_SELECTED_JOB_DESCRIPTIONS = 40;

export interface SourceVersion {
  readonly id: string;
  readonly sourceId: string;
  readonly name: string;
  readonly version: number;
  readonly kind: SourceKind;
  readonly detail: string;
  readonly fixture?: string;
  readonly status: SourceStatus;
  readonly listed: boolean;
}

export interface Preview {
  source: SourceVersion;
  url: string;
  pages?: readonly (readonly string[])[];
}

export interface Citation {
  sourceId: string;
  page: number;
  verificationStatus?: "verified_text" | "unverified";
  verificationReason?: "no_selectable_text" | "page_text_not_found" | "excerpt_not_found" | "not_checked" | null;
}

export interface Finding {
  criterion: string;
  status: "Matched" | "Partial" | "Not evidenced";
  explanation: string;
  importance?: "mandatory" | "preferred" | "unspecified" | null;
  citations: Citation[];
}

export interface RoleAssessment {
  jobVersionId: string;
  findings: Finding[];
}

export type Answer =
  | { kind: "fit"; heading: string; intro: string; assessment: RoleAssessment }
  | { kind: "comparison"; heading: string; intro: string; assessments: RoleAssessment[] }
  | {
      kind: "text";
      heading: string;
      intro: string;
      groundingBasis?: "document_evidence" | "general_guidance";
      steps?: string[];
      citations?: Citation[];
    };

export interface Turn {
  question: string;
  answer: Answer;
  /** Immutable document-version IDs used to produce this answer. */
  readonly sourceVersionIds: readonly string[];
}

export interface Conversation {
  readonly id: string;
  readonly title: string;
  readonly turns: readonly Turn[];
}

export interface WorkspaceSnapshot {
  sources: SourceVersion[];
  conversations: Conversation[];
}
