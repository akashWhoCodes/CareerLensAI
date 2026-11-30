"use client";

import {
  ArrowRight, ArrowUp, ChevronDown, CircleAlert, Files, LockKeyhole, LogOut,
  PanelLeftOpen, Plus, ScanLine, SquarePen,
} from "lucide-react";
import { useEffect, useRef, useState, type MouseEvent } from "react";
import { createClientId } from "@/lib/client-id";
import { MAX_QUESTION_LENGTH, MockWorkspace } from "@/lib/mock/workspace";
import type { Conversation, Preview, SourceKind, SourceVersion } from "@/lib/mock/types";
import type { SendTurnRequest } from "@/lib/api-contracts";
import type { WorkspaceAdapter } from "@/lib/workspace-adapter";
import { MAX_SELECTED_JOB_DESCRIPTIONS } from "@/lib/workspace-types";
import { SourcePanel } from "./source-panel";
import { PreviewDialog, UploadDialog } from "./source-dialogs";
import { ChatAnswer } from "./chat-answer";
import { Button } from "./ui/button";
import { DialogFrame } from "./ui/dialog";

const prompts = ["Assess my fit", "Compare selected roles", "What interview examples should I prepare?"];

interface WorkspaceProps {
  adapter?: WorkspaceAdapter;
  onSignOut?: () => void;
}

export function Workspace({ adapter: providedAdapter, onSignOut }: WorkspaceProps) {
  const [mock] = useState(() => new MockWorkspace());
  const [workspace] = useState(() => providedAdapter ?? mock);
  const [active, setActive] = useState(() => workspace.createConversation());
  const [history, setHistory] = useState<Conversation[]>([]);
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
  const [sourceErrors, setSourceErrors] = useState<Record<string, string>>({});
  const [workspaceError, setWorkspaceError] = useState("");
  const [workspaceLoaded, setWorkspaceLoaded] = useState(workspace.mode === "mock");
  const failNextSend = useRef(false);
  const failNextUpload = useRef(false);
  const pendingTurns = useRef(new Map<string, {
    question: string;
    resumeSourceVersionId: string;
    jobDescriptionSourceVersionIds: string[];
    requestId: string;
  }>());
  const navigationRequest = useRef(0);
  const drawerTrigger = useRef<HTMLElement | null>(null);
  const railTrigger = useRef<HTMLButtonElement>(null);
  const uploadTrigger = useRef<HTMLElement>(null);
  const previewTrigger = useRef<HTMLElement>(null);
  const scrollArea = useRef<HTMLDivElement>(null);
  const lastTurn = useRef<HTMLDivElement>(null);

  const allSources = new Map(sources.map((source) => [source.id, source]));
  const availableSources = sources.filter(({ listed, status }) =>
    listed || status === "cleanup_pending",
  );
  const resume = availableSources.find(({ kind, status }) => kind === "resume" && status === "ready");
  const selectedIds = [
    ...(resume ? [resume.id] : []),
    ...selectedJobs.filter((id) => {
      const source = allSources.get(id);
      return source?.kind === "job" && source.listed && source.status === "ready";
    }),
  ];
  const isSending = inFlight.includes(active.id);
  const draft = drafts[active.id] ?? "";
  const error = errors[active.id];
  const selectedSourceValues = selectedIds.flatMap((id) => {
    const source = allSources.get(id);
    return source ? [source] : [];
  });
  const selectedResume = selectedSourceValues.find(({ kind }) => kind === "resume");
  const hasReadyResume = selectedResume?.status === "ready";
  const selectedJobSourceIds = selectedSourceValues.filter(({ kind }) => kind === "job").map(({ id }) => id);
  const jobDescriptionCount = selectedJobSourceIds.length;
  const contextSummary = hasReadyResume
    ? `1 resume + ${jobDescriptionCount} ${jobDescriptionCount === 1 ? "job description" : "job descriptions"}`
    : `Resume required + ${jobDescriptionCount} ${jobDescriptionCount === 1 ? "job description" : "job descriptions"}`;
  const canAsk = Boolean(hasReadyResume && workspaceLoaded);
  const selectedJobCount = selectedSourceValues.filter(({ kind }) => kind === "job").length;
  const canCompare = selectedSourceValues.some(({ kind }) => kind === "resume") && selectedJobCount >= 2;
  const canAssess = selectedSourceValues.some(({ kind }) => kind === "resume") && selectedJobCount >= 1;

  useEffect(() => {
    let cancelled = false;
    let recoveryTimer: ReturnType<typeof setInterval> | undefined;
    void workspace.initialize().then((snapshot) => {
      if (cancelled) return;
      setSources(snapshot.sources);
      setHistory(snapshot.conversations);
      setWorkspaceLoaded(true);
      if (workspace.mode === "live") {
        const recoverPendingSources = () => {
          for (const source of workspace.listSources()) {
            if (source.status !== "processing") continue;
            void workspace.processSource(source.id).then(({ error: failure }) => {
              if (cancelled) return;
              setSources(workspace.listSources());
              const current = workspace.listSources().find(({ id }) => id === source.id);
              if (failure && current?.status !== "processing") {
                setSourceErrors((previous) => ({ ...previous, [source.id]: failure }));
              }
            });
          }
        };
        recoverPendingSources();
        recoveryTimer = setInterval(recoverPendingSources, 30_000);
      }
    }).catch(() => {
      if (!cancelled) {
        setWorkspaceError("Could not load your workspace. Refresh and try again.");
        setWorkspaceLoaded(true);
      }
    });
    return () => {
      cancelled = true;
      if (recoveryTimer) clearInterval(recoveryTimer);
      workspace.dispose();
    };
  }, [workspace]);
  useEffect(() => {
    if (lastTurn.current) {
      lastTurn.current.scrollIntoView({ block: "start" });
    } else if (scrollArea.current) {
      scrollArea.current.scrollTop = 0;
    }
  }, [active.id, active.turns.length]);

  function syncSources() {
    setSources(workspace.listSources());
  }

  function newChat() {
    navigationRequest.current += 1;
    setActive(workspace.createConversation());
    setDrawerOpen(false);
  }

  async function selectChat(id: string) {
    const request = ++navigationRequest.current;
    const conversation = await workspace.readConversation(id);
    if (request === navigationRequest.current && conversation) setActive(conversation);
    setDrawerOpen(false);
  }

  function toggleJob(id: string) {
    const source = allSources.get(id);
    if (source?.kind !== "job" || !source.listed || source.status !== "ready") return;
    if (selectedJobs.includes(id)) {
      setSelectedJobs((jobs) => jobs.filter((jobId) => jobId !== id));
    } else if (selectedJobs.length >= MAX_SELECTED_JOB_DESCRIPTIONS) {
      setAnnouncement(`Select up to ${MAX_SELECTED_JOB_DESCRIPTIONS} job descriptions for a turn.`);
    } else {
      setSelectedJobs((jobs) => [...jobs, id]);
    }
  }

  function focusSourceSelection(kind: "desktop" | "mobile") {
    const panel = document.querySelector<HTMLElement>(`[data-source-panel="${kind}"]`);
    const target = panel?.querySelector<HTMLInputElement>('input[type="checkbox"]:not(:disabled)')
      ?? panel?.querySelector<HTMLButtonElement>(".source-panel-top button");
    target?.focus();
  }

  function openSources(event: MouseEvent<HTMLButtonElement>) {
    drawerTrigger.current = event.currentTarget;
    if (window.matchMedia("(max-width: 1023px)").matches) {
      setDrawerOpen(true);
      requestAnimationFrame(() => requestAnimationFrame(() => focusSourceSelection("mobile")));
    } else {
      setRailOpen(true);
      requestAnimationFrame(() => focusSourceSelection("desktop"));
    }
  }

  async function loadSamples() {
    if (workspace.mode !== "mock") return;
    const added = await mock.loadSamples();
    syncSources();
    const firstJob = added.find(({ kind }) => kind === "job");
    if (firstJob) setSelectedJobs([firstJob.id]);
    setAnnouncement("Sample documents loaded.");
  }

  async function processSource(id: string, fail = false) {
    const processing = workspace.processSource(id, fail);
    syncSources();
    const { error: failure } = await processing;
    syncSources();
    const failed = workspace.listSources().some(
      (source) => source.id === id && source.status === "failed",
    );
    if (failed) setSelectedJobs((ids) => ids.filter((jobId) => jobId !== id));
    if (failure || failed) {
      const message = failure || "Processing failed. Retry or remove this file.";
      setSourceErrors((previous) => ({ ...previous, [id]: message }));
      setAnnouncement(message);
    } else {
      setSourceErrors((previous) => ({ ...previous, [id]: "" }));
      const processed = workspace.listSources().find((source) => source.id === id);
      if (processed?.kind === "job" && processed.status === "ready" && processed.listed) {
        setSelectedJobs((ids) => ids.includes(id) || ids.length >= MAX_SELECTED_JOB_DESCRIPTIONS
          ? ids
          : [...ids, id]);
      }
    }
  }

  function openUpload(event: MouseEvent<HTMLButtonElement>) {
    uploadTrigger.current = event.currentTarget;
    setUploadOpen(true);
  }

  async function addFile(kind: SourceKind, file: File, replace: boolean) {
    const { value, error: failure } = await workspace.addFile({ kind, file, replaceActiveResume: replace });
    if (!value) return failure;
    if (kind === "job") {
      setSelectedJobs((ids) => ids.length >= MAX_SELECTED_JOB_DESCRIPTIONS
        ? ids
        : [...ids, value.id]);
    }
    setUploadOpen(false);
    const fail = failNextUpload.current;
    failNextUpload.current = false;
    await processSource(value.id, fail);
  }

  async function removeSource(sourceId: string) {
    const removedVersionIds = workspace.listSources()
      .filter((source) => source.sourceId === sourceId)
      .map((source) => source.id);
    const { error: failure } = await workspace.removeSource(sourceId);
    if (failure) {
      syncSources();
      setAnnouncement(failure);
      return;
    }
    setSelectedJobs((ids) => ids.filter((jobId) => !removedVersionIds.includes(jobId)));
    syncSources();
    setAnnouncement("Source and all versions removed.");
  }

  async function removeFailedSourceVersion(id: string) {
    const { error: failure } = await workspace.removeFailedSourceVersion(id);
    if (failure) {
      syncSources();
      setAnnouncement(failure);
      return;
    }
    setSelectedJobs((ids) => ids.filter((jobId) => jobId !== id));
    syncSources();
    setAnnouncement("Failed resume version removed.");
  }

  async function openPreview(id: string, trigger: HTMLElement, page?: number) {
    const { value, error: failure } = await workspace.previewSource(id);
    if (!value) {
      setAnnouncement(failure);
      return;
    }
    previewTrigger.current = trigger;
    setPreview({ data: value, page });
  }

  function setDraft(id: string, text: string) {
    setDrafts((previous) => ({ ...previous, [id]: text }));
  }

  async function send(question: string) {
    const id = active.id;
    if (!canAsk || !selectedResume || !question.trim() || pending.current.has(id)) return;
    pending.current.add(id);
    setInFlight((ids) => [...ids, id]);
    setDraft(id, question);
    setErrors((previous) => ({ ...previous, [id]: "" }));
    const previous = pendingTurns.current.get(id);
    const sameRequest = previous?.question === question
      && previous.resumeSourceVersionId === selectedResume.id
      && previous.jobDescriptionSourceVersionIds.length === selectedJobSourceIds.length
      && previous.jobDescriptionSourceVersionIds.every(
        (jobId, index) => jobId === selectedJobSourceIds[index],
      );
    const requestId = sameRequest && previous ? previous.requestId : createClientId();
    pendingTurns.current.set(id, {
      question,
      resumeSourceVersionId: selectedResume.id,
      jobDescriptionSourceVersionIds: [...selectedJobSourceIds],
      requestId,
    });
    const fail = workspace.mode === "mock" && failNextSend.current;
    failNextSend.current = false;
    try {
      const request: SendTurnRequest = {
        clientTurnId: requestId,
        question,
        resumeSourceVersionId: selectedResume.id,
        jobDescriptionSourceVersionIds: selectedJobSourceIds,
      };
      const { value, error: failure } = await workspace.sendTurn(id, request, { simulateFailure: fail });
      if (value) {
        setActive((current) => current.id === id ? value : current);
        setHistory(workspace.listConversations());
        setDraft(id, "");
        pendingTurns.current.delete(id);
        setAnnouncement(workspace.mode === "mock" ? "Sample answer ready." : "Answer ready.");
      } else {
        setErrors((previous) => ({ ...previous, [id]: failure }));
      }
    } catch {
      setErrors((previous) => ({ ...previous, [id]: "Could not send your question. Your draft is still here." }));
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
    onRemoveFailedVersion: removeFailedSourceVersion,
    onRetry: processSource,
    sourceErrors,
  };

  function renderSourcePills(className: string) {
    return (
      <ul className={`${className} context-list`} aria-label="Selected sources">
        {selectedSourceValues.map((source) => (
          <li key={source.id}>
            {source.status === "ready" ? (
              <button type="button" className="context-pill"
                onClick={(event) => openPreview(source.id, event.currentTarget)}>
                {source.kind === "resume" && <LockKeyhole size={12} aria-hidden="true" />}{source.name}, version {source.version}{source.kind === "resume" ? ", always included" : ""}
              </button>
            ) : <span className="context-pill context-unavailable">{source.name}, version {source.version}, unavailable</span>}
          </li>
        ))}
      </ul>
    );
  }

  return (
    <div className="workspace" data-workspace-loaded={workspaceLoaded}>
      <header className="workspace-header">
        <div className="workspace-brand">
          <span className="brand-mark" aria-hidden="true"><ScanLine size={20} /></span>
          <span>CareerLens<span className="brand-suffix">AI</span></span>
        </div>
        <p className="workspace-caption">Career intelligence workspace</p>
        <a className="source-code-link" href="https://github.com/akashWhoCodes/CareerLensAI" target="_blank"
          rel="noreferrer" aria-label="Source code on GitHub" title="Source code on GitHub">
          <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
            <path d="M12 .8a11.2 11.2 0 0 0-3.54 21.83c.56.1.77-.24.77-.54v-2.08c-3.14.68-3.8-1.33-3.8-1.33-.5-1.3-1.22-1.65-1.22-1.65-1-.68.08-.67.08-.67 1.1.08 1.68 1.13 1.68 1.13.98 1.68 2.58 1.2 3.2.92.1-.71.38-1.2.7-1.48-2.5-.28-5.13-1.25-5.13-5.56 0-1.23.44-2.24 1.13-3.03-.11-.28-.49-1.43.11-2.99 0 0 .92-.3 3.08 1.16a10.7 10.7 0 0 1 5.6 0c2.13-1.46 3.06-1.16 3.06-1.16.61 1.56.23 2.71.12 2.99.7.79 1.12 1.8 1.12 3.03 0 4.32-2.63 5.27-5.14 5.55.4.35.75 1.03.75 2.08v3.09c0 .3.2.65.78.54A11.2 11.2 0 0 0 12 .8Z" />
          </svg><span>Source code</span>
        </a>
        {workspace.mode === "mock" ? <details className="mock-menu">
          <summary><span className="mock-label">Mock<span className="mock-label-extra"> mode</span></span><ChevronDown size={14} /></summary>
          <div className="mock-menu-content">
            <p>Answers use synthetic sample documents. Uploaded PDFs stay in this browser session.</p>
            <p>Open source under <a className="license-link" href="https://github.com/akashWhoCodes/CareerLensAI/blob/main/LICENSE"
              target="_blank" rel="noreferrer">AGPL-3.0</a>.</p>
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
        </details> : (
          <Button variant="ghost" className="ml-auto" onClick={onSignOut}>
            <LogOut size={16} /> Sign out
          </Button>
        )}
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
            <Button variant="ghost" className="drawer-trigger size-11 px-0"
              aria-label="Open sources" aria-haspopup="dialog" onClick={openSources}><PanelLeftOpen /></Button>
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
              <p>Sources can change between messages</p>
            </div>
            <Button variant="ghost" className="source-control" aria-label={`Manage sources for next message (${contextSummary})`}
              onClick={openSources}>
              <Files size={17} /><span className="source-control-label">Sources</span>
              <span className="source-control-count" aria-hidden="true">{selectedIds.length}</span>
            </Button>
            <Button variant="ghost" className="new-chat-icon size-11 px-0" aria-label="Start a new chat" title="New chat" onClick={newChat}>
              <SquarePen />
            </Button>
          </div>

          {selectedSourceValues.length > 0 && (
            <div className="context-bar">
              <div className="reading-column">
                <p className="context-note">Sources for your next message</p>
                {renderSourcePills("context-desktop-list")}
                <details className="context-disclosure">
                  <summary>
                    <span><LockKeyhole size={14} aria-hidden="true" />{contextSummary}</span>
                    <ChevronDown size={15} aria-hidden="true" />
                  </summary>
                  {renderSourcePills("context-mobile-list")}
                </details>
              </div>
            </div>
          )}

          <div className="conversation-scroll" ref={scrollArea}>
            {workspaceError && <p className="inline-error" role="alert">{workspaceError}</p>}
            {active.turns.length ? (
              <div className="reading-column chat-log" role="region" aria-label="Conversation messages">
                {active.turns.map(({ question, answer }, index) => (
                  <div className="chat-turn" key={index} ref={index === active.turns.length - 1 ? lastTurn : undefined}>
                    <div className="user-turn"><div><span className="sr-only">You asked: </span>{question}</div></div>
                    <ChatAnswer
                      answer={answer}
                      sources={allSources}
                      onPreview={openPreview}
                      simulated={workspace.mode === "mock"}
                    />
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
                    {workspace.mode === "mock" && <Button variant="primary" className="min-h-11" onClick={loadSamples}>Load sample documents <ArrowRight /></Button>}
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
            {active.turns.length > 0 && !isSending && !error && (
              <div className="reading-column follow-up-disclosure">
                <details>
                  <summary>Suggested follow-up</summary>
                  <Button className="prompt-button" onClick={() => send("What interview follow-up should I prepare?")}>Prepare an interview follow-up <ArrowRight /></Button>
                </details>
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
              <form onSubmit={(event) => { event.preventDefault(); void send(draft); }} className="composer">
                <div className="composer-entry">
                  <label htmlFor="question" className="sr-only">Ask a question</label>
                  <textarea id="question" rows={1} maxLength={MAX_QUESTION_LENGTH} value={draft} disabled={!canAsk}
                    readOnly={isSending} placeholder={canAsk ? "Ask about your resume or selected roles…" : "Add a ready resume to start a conversation…"}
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
                  <button type="button" className="composer-source-trigger" aria-label={`Manage sources (${contextSummary})`}
                    onClick={openSources}>
                    <LockKeyhole size={14} aria-hidden="true" />{contextSummary}
                  </button>
                  {!hasReadyResume
                    ? <span>Add a ready resume to enable chat.</span>
                    : <span>For your next message.</span>}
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
      {uploadOpen && <UploadDialog onClose={() => setUploadOpen(false)} restoreTo={uploadTrigger} hasResume={Boolean(resume)} persistent={workspace.mode === "live"} onUpload={addFile} />}
      {preview && <PreviewDialog preview={preview.data} initialPage={preview.page} onClose={() => setPreview(undefined)} restoreTo={previewTrigger} />}
    </div>
  );
}
