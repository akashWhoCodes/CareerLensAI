"use client";

import {
  ArrowRight, ArrowUp, ChevronDown, CircleAlert, Files, LockKeyhole,
  PanelLeftOpen, Plus, ScanLine, SquarePen,
} from "lucide-react";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { MAX_QUESTION_LENGTH, MockWorkspace } from "@/lib/mock/workspace";
import type { Preview, SourceKind, SourceVersion } from "@/lib/mock/types";
import { SourcePanel } from "./source-panel";
import { PreviewDialog, UploadDialog } from "./source-dialogs";
import { ChatAnswer } from "./chat-answer";
import { Button } from "./ui/button";
import { DialogFrame } from "./ui/dialog";

const prompts = ["Assess my fit", "Compare selected roles", "What interview examples should I prepare?"];

export function Workspace() {
  const [mock] = useState(() => new MockWorkspace());
  const [active, setActive] = useState(() => mock.createConversation());
  const [history, setHistory] = useState(() => mock.listConversations());
  const [sources, setSources] = useState<SourceVersion[]>([]);
  const [selectedJobs, setSelectedJobs] = useState<string[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [inFlight, setInFlight] = useState<string[]>([]);
  const pending = useRef(new Set<string>());
  const [railOpen, setRailOpen] = useState(true);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [preview, setPreview] = useState<{ data: Preview; page?: number }>();
  const [announcement, setAnnouncement] = useState("");
  const failNextSend = useRef(false);
  const failNextUpload = useRef(false);
  const drawerTrigger = useRef<HTMLButtonElement>(null);
  const railTrigger = useRef<HTMLButtonElement>(null);
  const uploadTrigger = useRef<HTMLElement>(null);
  const previewTrigger = useRef<HTMLElement>(null);
  const scrollArea = useRef<HTMLDivElement>(null);
  const lastTurn = useRef<HTMLDivElement>(null);

  const allSources = new Map(sources.map((source) => [source.id, source]));
  const availableSources = sources.filter(({ listed }) => listed);
  const resume = availableSources.find(({ kind, status }) => kind === "resume" && status === "ready");
  const isPinned = active.turns.length > 0;
  const selectedIds = isPinned ? active.sourceIds : [
    ...(resume ? [resume.id] : []),
    ...selectedJobs.filter((id) => allSources.get(id)?.status === "ready"),
  ];
  const hasUnavailable = selectedIds.some((id) => allSources.get(id)?.status !== "ready");
  const canAsk = selectedIds.length > 0 && !hasUnavailable;
  const isSending = inFlight.includes(active.id);
  const draft = drafts[active.id] ?? "";
  const error = errors[active.id];
  const selectedSourceValues = selectedIds.flatMap((id) => {
    const source = allSources.get(id);
    return source ? [source] : [];
  });
  const selectedJobCount = selectedSourceValues.filter(({ kind }) => kind === "job").length;
  const canCompare = selectedSourceValues.some(({ kind }) => kind === "resume") && selectedJobCount >= 2;
  const canAssess = selectedSourceValues.some(({ kind }) => kind === "resume") && selectedJobCount >= 1;

  useEffect(() => () => mock.dispose(), [mock]);
  useEffect(() => {
    if (lastTurn.current) {
      lastTurn.current.scrollIntoView({ block: "start" });
    } else if (scrollArea.current) {
      scrollArea.current.scrollTop = 0;
    }
  }, [active.id, active.turns.length]);

  function syncSources() {
    setSources(mock.listSources());
  }

  function newChat() {
    setActive(mock.createConversation());
    setDrawerOpen(false);
  }

  function selectChat(id: string) {
    const conversation = mock.readConversation(id);
    if (conversation) setActive(conversation);
    setDrawerOpen(false);
  }

  function toggleJob(id: string) {
    const jobs = selectedIds.filter((sourceId) => allSources.get(sourceId)?.kind === "job" && allSources.get(sourceId)?.listed);
    setSelectedJobs(jobs.includes(id) ? jobs.filter((jobId) => jobId !== id) : [...jobs, id]);
    if (isPinned) {
      setActive(mock.createConversation());
      setAnnouncement("Source selection changed. Started a new conversation.");
    }
  }

  async function loadSamples() {
    const added = await mock.loadSamples();
    syncSources();
    const firstJob = added.find(({ kind }) => kind === "job");
    if (firstJob) setSelectedJobs([firstJob.id]);
    setAnnouncement("Sample documents loaded.");
  }

  async function processSource(id: string, fail = false) {
    const processing = mock.processSource(id, fail);
    syncSources();
    await processing;
    syncSources();
  }

  function openUpload(event: MouseEvent<HTMLButtonElement>) {
    uploadTrigger.current = event.currentTarget;
    setUploadOpen(true);
  }

  async function addFile(kind: SourceKind, file: File, replace: boolean) {
    const { value, error: failure } = await mock.addFile(kind, file, replace);
    if (!value) return failure;
    if (kind === "job") setSelectedJobs((ids) => [...ids, value.id]);
    setUploadOpen(false);
    const fail = failNextUpload.current;
    failNextUpload.current = false;
    await processSource(value.id, fail);
  }

  async function removeSource(id: string) {
    await mock.removeSource(id);
    setSelectedJobs((ids) => ids.filter((jobId) => jobId !== id));
    syncSources();
    setAnnouncement("Source removed.");
  }

  async function openPreview(id: string, trigger: HTMLElement, page?: number) {
    const data = await mock.previewSource(id);
    if (!data) {
      setAnnouncement("This source is unavailable.");
      return;
    }
    previewTrigger.current = trigger;
    setPreview({ data, page });
  }

  function setDraft(id: string, text: string) {
    setDrafts((previous) => ({ ...previous, [id]: text }));
  }

  async function send(question: string) {
    const id = active.id;
    if (!canAsk || !question.trim() || pending.current.has(id)) return;
    pending.current.add(id);
    setInFlight((ids) => [...ids, id]);
    setDraft(id, question);
    setErrors((previous) => ({ ...previous, [id]: "" }));
    const fail = failNextSend.current;
    failNextSend.current = false;
    try {
      const { value, error: failure } = await mock.sendTurn(id, question, selectedIds, fail);
      if (value) {
        setActive((current) => current.id === id ? value : current);
        setHistory(mock.listConversations());
        setDraft(id, "");
        setAnnouncement("Sample answer ready.");
      } else {
        setErrors((previous) => ({ ...previous, [id]: failure }));
      }
    } finally {
      pending.current.delete(id);
      setInFlight((ids) => ids.filter((pendingId) => pendingId !== id));
    }
  }

  const panel = {
    sources: availableSources,
    history,
    activeId: active.id,
    selectedIds,
    onAdd: openUpload,
    onNew: newChat,
    onOpenChat: selectChat,
    onToggle: toggleJob,
    onPreview: openPreview,
    onRemove: removeSource,
    onRetry: processSource,
  };

  return (
    <div className="workspace">
      <header className="workspace-header">
        <div className="workspace-brand">
          <span className="brand-mark" aria-hidden="true"><ScanLine size={20} /></span>
          <span>CareerLens<span className="brand-suffix">AI</span></span>
        </div>
        <p className="workspace-caption">Career intelligence workspace</p>
        <details className="mock-menu">
          <summary>Mock mode<ChevronDown size={14} /></summary>
          <div className="mock-menu-content">
            <p>Answers use synthetic sample documents. Uploaded PDFs stay in this browser session.</p>
            <Button variant="ghost" onClick={(event) => {
              failNextUpload.current = true;
              setAnnouncement("The next PDF processing attempt will simulate a failure.");
              const menu = event.currentTarget.closest("details");
              if (menu) menu.open = false;
              menu?.querySelector("summary")?.focus();
            }}>Simulate next processing failure</Button>
            <Button variant="ghost" onClick={(event) => {
              failNextSend.current = true;
              setAnnouncement("The next send will simulate a failure.");
              const menu = event.currentTarget.closest("details");
              if (menu) menu.open = false;
              menu?.querySelector("summary")?.focus();
            }}>Simulate next send failure</Button>
          </div>
        </details>
      </header>

      <div className={`workspace-body ${railOpen ? "rail-open" : "rail-closed"}`}>
        <aside className="sources-rail" aria-label="Sources" id="desktop-sources">
          <SourcePanel {...panel} onCollapse={() => {
            setRailOpen(false);
            requestAnimationFrame(() => railTrigger.current?.focus());
          }} />
        </aside>

        <main className="conversation" aria-label="Conversation">
          <div className="conversation-header">
            <Button variant="ghost" ref={drawerTrigger} className="drawer-trigger size-11 px-0"
              aria-label="Open sources" aria-haspopup="dialog" onClick={() => setDrawerOpen(true)}><PanelLeftOpen /></Button>
            {!railOpen && (
              <Button variant="ghost" ref={railTrigger} className="rail-trigger size-11 px-0"
                aria-label="Expand sources" aria-controls="desktop-sources" aria-expanded={false}
                onClick={() => {
                  setRailOpen(true);
                  requestAnimationFrame(() => document.querySelector<HTMLButtonElement>('[aria-label="Collapse sources"]')?.focus());
                }}><PanelLeftOpen /></Button>
            )}
            <div className="conversation-heading">
              <h1 title={active.title}>{active.title}</h1>
              <p>{isPinned ? "Source versions pinned" : "Document-grounded chat"}</p>
            </div>
            <Button variant="ghost" className="new-chat-icon size-11 px-0" aria-label="Start a new chat" title="New chat" onClick={newChat}>
              <SquarePen />
            </Button>
          </div>

          {isPinned && (
            <div className="context-bar">
              <div className="reading-column">
                <ul className="context-list" aria-label="Pinned sources">
                  {selectedSourceValues.map((source) => (
                    <li key={source.id}>
                      {source.status === "ready" ? (
                        <button type="button" className="context-pill"
                          onClick={(event) => openPreview(source.id, event.currentTarget)}>
                          <LockKeyhole size={12} />{source.name}, version {source.version}
                        </button>
                      ) : <span className="context-pill context-unavailable">{source.name}, version {source.version}, unavailable</span>}
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          <div className="conversation-scroll" ref={scrollArea}>
            {active.turns.length ? (
              <div className="reading-column chat-log" role="region" aria-label="Conversation messages">
                {active.turns.map(({ question, answer }, index) => (
                  <div className="chat-turn" key={index} ref={index === active.turns.length - 1 ? lastTurn : undefined}>
                    <div className="user-turn"><div><span className="sr-only">You asked: </span>{question}</div></div>
                    <ChatAnswer answer={answer} sources={allSources} onPreview={openPreview} />
                  </div>
                ))}
                {isSending && <p className="turn-loading" role="status">Preparing sample answer…</p>}
              </div>
            ) : (
              <div className="reading-column welcome">
                <h2>Your next move starts here.</h2>
                <p className="welcome-description">Understand your fit for a role, identify gaps, and compare opportunities using your resume and job descriptions.</p>
                {!availableSources.length && (
                  <div className="welcome-actions">
                    <Button variant="primary" className="min-h-11" onClick={loadSamples}>Load sample documents <ArrowRight /></Button>
                    <Button className="min-h-11" onClick={openUpload}><Plus /> Upload a PDF</Button>
                  </div>
                )}
                {availableSources.length > 0 && canAsk && (
                  <div className="suggested" aria-label="Suggested questions">
                    {prompts.map((prompt, index) => (
                      <Button key={prompt} className="prompt-button" disabled={isSending || (index === 0 && !canAssess) || (index === 1 && !canCompare)}
                        onClick={() => send(prompt)}>{prompt}<ArrowRight /></Button>
                    ))}
                  </div>
                )}
                {isSending && <p className="turn-loading" role="status">Preparing sample answer…</p>}
              </div>
            )}
          </div>

          <div className="composer-area">
            <div className="reading-column">
              {error && (
                <div className="composer-error" role="alert">
                  <CircleAlert size={16} /><span>{error}</span>
                  {canAsk && <Button variant="ghost" className="ml-auto min-h-8 px-2" disabled={!draft.trim() || isSending} onClick={() => send(draft)}>Retry send</Button>}
                </div>
              )}
              {isPinned && !isSending && !hasUnavailable && !error && (
                <div className="follow-ups">
                  <Button className="prompt-button" onClick={() => send("What interview follow-up should I prepare?")}>Prepare an interview follow-up <ArrowRight /></Button>
                </div>
              )}
              <form onSubmit={(event) => { event.preventDefault(); void send(draft); }} className="composer">
                <div className="composer-entry">
                  <label htmlFor="question" className="sr-only">Ask a question</label>
                  <textarea id="question" rows={2} maxLength={MAX_QUESTION_LENGTH} value={draft} disabled={!canAsk}
                    readOnly={isSending} placeholder={canAsk ? "Ask about your selected sources…" : "Ask about a resume or job description…"}
                    onChange={(event) => setDraft(active.id, event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                        event.preventDefault();
                        void send(draft);
                      }
                    }} />
                  <Button type="submit" variant="primary" className="size-11 px-0" aria-label="Send question"
                    disabled={!canAsk || !draft.trim() || isSending}><ArrowUp /></Button>
                </div>
                <div className="composer-context">
                  <span><Files size={15} />{selectedIds.length} {isPinned ? "pinned" : "selected"} {selectedIds.length === 1 ? "source" : "sources"}</span>
                  {hasUnavailable
                    ? <span>Start a new chat with ready sources.</span>
                    : !canAsk
                      ? <span>Add or select a ready source.</span>
                      : <span>Answers are simulated.</span>}
                </div>
              </form>
            </div>
          </div>
        </main>
      </div>

      <p className="sr-only" role="status">{announcement}</p>
      <DialogFrame open={drawerOpen} onClose={() => setDrawerOpen(false)} title="Sources" layout="drawer" restoreTo={drawerTrigger}>
        <SourcePanel {...panel} />
      </DialogFrame>
      {uploadOpen && <UploadDialog onClose={() => setUploadOpen(false)} restoreTo={uploadTrigger} hasResume={Boolean(resume)} onUpload={addFile} />}
      {preview && <PreviewDialog preview={preview.data} initialPage={preview.page} onClose={() => setPreview(undefined)} restoreTo={previewTrigger} />}
    </div>
  );
}
