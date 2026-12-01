// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { FileText } from "lucide-react";
import type { Answer, Citation, Finding, SourceVersion } from "@/lib/mock/types";

type PreviewSource = (id: string, trigger: HTMLElement, page?: number) => void;
interface AnswerProps {
  answer: Answer;
  sources: ReadonlyMap<string, SourceVersion>;
  onPreview: PreviewSource;
  simulated?: boolean;
}

function CitationLinks({
  citations, sources, onPreview,
}: { citations: Citation[] } & Pick<AnswerProps, "sources" | "onPreview">) {
  return (
    <ul className="citation-list" aria-label="Citations">
      {citations.map(({ sourceId, page, verificationStatus, verificationReason }) => {
        const source = sources.get(sourceId);
        const text = `${source?.name ?? "Source"}, page ${page}`;
        const verificationText = verificationStatus === undefined
          ? null
          : verificationStatus === "verified_text"
          ? "Excerpt found in selectable page text; claim relevance is not checked."
          : verificationReason === "no_selectable_text"
            ? "Page has no selectable text; excerpt could not be verified."
            : verificationReason === "page_text_not_found"
              ? "Page text could not be extracted; excerpt could not be verified."
              : verificationReason === "excerpt_not_found"
                ? "Excerpt was not found in extracted page text."
                : "Excerpt verification is unavailable.";
        return (
          <li key={`${sourceId}-${page}`}>
            {source?.status === "ready" ? (
              <button type="button" className="citation" aria-label={`${source.name}, version ${source.version}, page ${page}`}
                onClick={(event) => onPreview(sourceId, event.currentTarget, page)}><FileText size={13} />{text}</button>
            ) : <span className="citation citation-unavailable">{text}, unavailable</span>}
            {verificationText && <span className="citation-verification">{verificationText}</span>}
          </li>
        );
      })}
    </ul>
  );
}

const statuses: Finding["status"][] = ["Matched", "Partial", "Not evidenced"];
const findingStyles = {
  "Matched": "finding-matched",
  "Partial": "finding-partial",
  "Not evidenced": "finding-missing",
};

export function ChatAnswer({ answer, sources, onPreview, simulated = true }: AnswerProps) {
  const cite = (citations: Citation[]) => <CitationLinks citations={citations} sources={sources} onPreview={onPreview} />;
  const fitSource = answer.kind === "fit" ? sources.get(answer.assessment.jobVersionId) : undefined;

  return (
    <article className="chat-answer" aria-label={simulated ? "Assistant answer, simulated" : "Assistant answer"}>
      <div className="answer-content">
        <h2>{answer.heading}</h2>
        {answer.kind === "text" && answer.groundingBasis === "general_guidance" && (
          <p className="answer-grounding-note">General guidance, not based on selected documents.</p>
        )}
        {fitSource && <p className="answer-version">Job description, version {fitSource.version}</p>}
        <p className="answer-intro">{answer.intro}</p>
        {answer.kind === "fit" && (
          <ul className="finding-list">
            {answer.assessment.findings.map((finding) => (
              <li key={finding.criterion}>
                <div className="finding-heading">
                  <span className={`finding-status ${findingStyles[finding.status]}`}>{finding.status}</span>
                  <h3>{finding.criterion}</h3>
                </div>
                {finding.importance && <p className="finding-importance">{finding.importance} requirement</p>}
                <p>{finding.explanation}</p>
                {cite(finding.citations)}
              </li>
            ))}
          </ul>
        )}
        {answer.kind === "comparison" && (
          <div className="comparison-scroll" role="region" aria-label="Scrollable comparison table" tabIndex={0}>
            <table aria-label="Role comparison">
              <thead>
                <tr><th scope="col">Role</th>{statuses.map((status) => <th key={status} scope="col">{status}</th>)}</tr>
              </thead>
              <tbody>
                {answer.assessments.map(({ jobVersionId, findings }) => {
                  const source = sources.get(jobVersionId);
                  return (
                    <tr key={jobVersionId}>
                      <th scope="row">{source?.name}<span>Job description, version {source?.version}</span></th>
                      {statuses.map((status) => (
                        <td key={status}>
                          {findings.filter((finding) => finding.status === status).map((finding) => (
                            <div key={finding.criterion} className="comparison-finding">
                              <strong>{finding.criterion}</strong>
                            {finding.importance && <span className="finding-importance">{finding.importance} requirement</span>}
                              <p>{finding.explanation}</p>
                              {cite(finding.citations)}
                            </div>
                          ))}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {answer.kind === "text" && answer.steps && <ol className="answer-steps">{answer.steps.map((step) => <li key={step}>{step}</li>)}</ol>}
        {answer.kind === "text" && answer.citations && cite(answer.citations)}
      </div>
    </article>
  );
}
