import { FileText, History, LockKeyhole, PanelLeftClose, Plus, RotateCw, X } from "lucide-react";
import type { MouseEvent } from "react";
import type { Conversation, SourceVersion } from "@/lib/mock/types";
import { Button } from "./ui/button";

interface SourcePanelProps {
  sources: readonly SourceVersion[];
  history: readonly Conversation[];
  activeId: string;
  selectedIds: readonly string[];
  onAdd: (event: MouseEvent<HTMLButtonElement>) => void;
  onNew: () => void;
  onOpenChat: (id: string) => void;
  onToggle: (id: string) => void;
  onPreview: (id: string, trigger: HTMLElement) => void;
  onRemove: (id: string) => void;
  onRetry: (id: string) => void;
  sourceErrors?: Readonly<Record<string, string>>;
  onCollapse?: () => void;
}

export function SourcePanel({
  sources, history, activeId, selectedIds, onAdd, onNew, onOpenChat, onToggle,
  onPreview, onRemove, onRetry, sourceErrors = {}, onCollapse,
}: SourcePanelProps) {
  const resume = sources.filter(({ kind }) => kind === "resume");
  const jobs = sources.filter(({ kind }) => kind === "job");
  const panelKind = onCollapse ? "desktop" : "mobile";

  function sourceRow(source: SourceVersion) {
    const ready = source.status === "ready";
    return (
      <li key={source.id} className={`source-row ${selectedIds.includes(source.id) ? "source-selected" : ""}`}>
        <div className="source-row-content">
          {source.kind === "job" ? (
            <label className="source-check">
              <input type="checkbox" checked={selectedIds.includes(source.id)} disabled={!ready}
                aria-label={source.name} aria-describedby={`${panelKind}-source-selection-note`}
                onChange={() => onToggle(source.id)} />
            </label>
          ) : (
            <span className="source-icon"><FileText size={17} /></span>
          )}
          <div className="min-w-0 grow">
            <div className="source-name-line">
              <p className="source-name" title={source.name}>{source.name}</p>
              {source.kind === "resume" && (
                <span className="source-required-indicator"><LockKeyhole size={12} aria-hidden="true" />Always included</span>
              )}
            </div>
            <p className="source-detail" title={`${source.detail}, version ${source.version}`}>
              {source.detail}, version {source.version}
            </p>
          </div>
        </div>
        {source.status === "failed" && (
          <p className="source-error" role="status">
            {sourceErrors[source.id] || "Processing failed. Retry or remove this file."}
          </p>
        )}
        <div className="source-row-actions">
          <span className={`source-status status-${source.status}`} role="status">
            {ready ? "Ready" : source.status === "processing" ? "Processing" : "Failed"}
          </span>
          <div className="flex">
            {ready && (
              <Button variant="ghost" className="source-action" aria-label={`Preview ${source.name}`} title="Preview PDF"
                onClick={(event) => onPreview(source.id, event.currentTarget)}><FileText /></Button>
            )}
            {source.status === "failed" && (
              <Button variant="ghost" className="source-action" aria-label={`Retry ${source.name}`} title="Retry processing"
                onClick={() => onRetry(source.id)}><RotateCw /></Button>
            )}
            <Button variant="ghost" className="source-action" aria-label={`Remove ${source.name}`} title="Remove source"
              onClick={() => onRemove(source.id)}><X /></Button>
          </div>
        </div>
      </li>
    );
  }

  return (
    <div className="source-panel" data-source-panel={panelKind}>
      {onCollapse && (
        <div className="source-panel-heading">
          <h2>Sources</h2>
          <Button variant="ghost" className="size-10 px-0" aria-label="Collapse sources" onClick={onCollapse}>
            <PanelLeftClose />
          </Button>
        </div>
      )}
      <div className="source-panel-top">
        <Button onClick={onAdd} className="w-full justify-start bg-surface"><Plus /> Add sources</Button>
      </div>
      <p className="source-selection-note" id={`${panelKind}-source-selection-note`}>
        Selected job descriptions will be used for your next message. Earlier answers keep their original source versions.
      </p>
      <div className="source-groups">
        <section aria-labelledby={onCollapse ? "desktop-resume" : "drawer-resume"}>
          <h3 id={onCollapse ? "desktop-resume" : "drawer-resume"}>Resume</h3>
          {resume.length ? <ul className="source-list">{resume.map(sourceRow)}</ul>
            : <p className="source-empty">Add a ready resume to enable conversations. It is always included.</p>}
        </section>
        <section aria-labelledby={onCollapse ? "desktop-jobs" : "drawer-jobs"}>
          <h3 id={onCollapse ? "desktop-jobs" : "drawer-jobs"}>Job descriptions</h3>
          {jobs.length ? <ul className="source-list">{jobs.map(sourceRow)}</ul>
            : <p className="source-empty">Add roles to assess fit and compare opportunities.</p>}
        </section>
      </div>
      <section className="chat-history" aria-label="Conversation history">
        <div className="history-heading">
          <h3><History size={15} /> History</h3>
          <Button variant="ghost" className="min-h-9 px-2" onClick={onNew}><Plus /> New chat</Button>
        </div>
        {history.length ? (
          <ul className="history-list">
            {history.map(({ id, title }) => (
              <li key={id}>
                <button type="button" aria-current={activeId === id ? "true" : undefined} title={title}
                  className="history-entry" onClick={() => onOpenChat(id)}>{title}</button>
              </li>
            ))}
          </ul>
        ) : <p className="history-empty">Your conversations will appear here.</p>}
      </section>
    </div>
  );
}
