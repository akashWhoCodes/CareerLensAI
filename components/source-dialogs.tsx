// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
"use client";

import { ArrowLeft, ArrowRight, ExternalLink, Upload } from "lucide-react";
import { useState, type FormEvent, type RefObject } from "react";
import type { Preview, SourceKind } from "@/lib/mock/types";
import { Button } from "./ui/button";
import { DialogFrame } from "./ui/dialog";

interface UploadDialogProps {
  onClose: () => void;
  restoreTo: RefObject<HTMLElement | null>;
  hasResume: boolean;
  persistent?: boolean;
  onUpload: (kind: SourceKind, file: File, replace: boolean) => Promise<string | undefined>;
}

export function UploadDialog({ onClose, restoreTo, hasResume, persistent = false, onUpload }: UploadDialogProps) {
  const [kind, setKind] = useState<SourceKind>("resume");
  const [file, setFile] = useState<File>();
  const [replace, setReplace] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const replacing = kind === "resume" && hasResume;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    if (!file) {
      setError("Choose a PDF file to continue.");
      return;
    }
    if (replacing && !replace) {
      setError("Confirm replacing the active resume before continuing.");
      return;
    }
    setPending(true);
    setError("");
    const failure = await onUpload(kind, file, replace);
    if (failure) {
      setError(failure);
      setPending(false);
    }
  }

  return (
    <DialogFrame open onClose={onClose} title="Add sources" restoreTo={restoreTo}
      description={persistent
        ? "Add a resume or job description. PDFs are stored privately for your authenticated workspace."
        : "Add a resume or job description. Your PDF stays in this browser session."}>
      <form onSubmit={submit} className="upload-form">
        <label className="form-label" htmlFor="source-type">Document type</label>
        <select id="source-type" value={kind} onChange={(event) => {
          setKind(event.target.value === "job" ? "job" : "resume");
          setReplace(false);
          setError("");
        }}>
          <option value="resume">Resume</option>
          <option value="job">Job description</option>
        </select>
        <label className="form-label" htmlFor="source-file">PDF file</label>
        <input id="source-file" type="file" accept=".pdf,application/pdf" aria-describedby="file-guidance"
          onChange={(event) => { setFile(event.target.files?.[0]); setError(""); }} />
        <p id="file-guidance" className="text-sm text-secondary">PDF up to 10 MB. Local uploads are available for preview.</p>
        {replacing && (
          <label className="replace-check">
            <input type="checkbox" checked={replace} onChange={(event) => setReplace(event.target.checked)} />
            <span>Replace the active resume for new messages. Earlier turns keep their original version.</span>
          </label>
        )}
        {error && <p role="alert" className="inline-error">{error}</p>}
        <div className="dialog-actions">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={pending}><Upload />{pending ? "Checking PDF…" : "Add PDF"}</Button>
        </div>
      </form>
    </DialogFrame>
  );
}

interface PreviewDialogProps {
  preview: Preview;
  initialPage?: number;
  onClose: () => void;
  restoreTo: RefObject<HTMLElement | null>;
}

export function PreviewDialog({ preview, initialPage, onClose, restoreTo }: PreviewDialogProps) {
  const { source, url, pages } = preview;
  const [page, setPage] = useState(initialPage ?? 1);
  const src = pages ? `${url}#page=${page}` : url;
  return (
    <DialogFrame open onClose={onClose} title={source.name} restoreTo={restoreTo} layout="preview"
      description={`${source.detail}, version ${source.version}`}>
      <div className="preview-toolbar">
        <div className="preview-page-controls">
          {pages && <Button variant="ghost" className="size-11 px-0" aria-label="Previous page" disabled={page === 1}
            onClick={() => setPage(page - 1)}><ArrowLeft /></Button>}
          <span aria-live="polite">{pages ? `Page ${page} of ${pages.length}` : "Page count unavailable"}</span>
          {pages && <Button variant="ghost" className="size-11 px-0" aria-label="Next page" disabled={page === pages.length}
            onClick={() => setPage(page + 1)}><ArrowRight /></Button>}
        </div>
        <a href={src} target="_blank" rel="noreferrer" className="preview-link">Open PDF <ExternalLink size={15} /></a>
      </div>
      <div className="preview-body">
        {pages && (
          <details className="page-text">
            <summary>Read page text</summary>
            <div>{pages[page - 1].map((line) => <p key={line}>{line}</p>)}</div>
          </details>
        )}
        <iframe key={src} title={pages ? `${source.name}, page ${page}` : source.name} src={src} />
      </div>
    </DialogFrame>
  );
}
