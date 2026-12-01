// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
"use client";

import { ScanLine } from "lucide-react";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import type { Session, SupabaseClient } from "@supabase/supabase-js";
import { LiveWorkspace } from "@/lib/live/workspace";
import { getSupabaseBrowserClient, hasSupabaseBrowserConfig } from "@/lib/live/supabase";
import { Button } from "./ui/button";
import { Workspace } from "./workspace";

export function LiveApp() {
  const configurationError = !hasSupabaseBrowserConfig();
  const [client] = useState<SupabaseClient | null>(() => (
    typeof window === "undefined" || configurationError
      ? null
      : getSupabaseBrowserClient()
  ));
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(configurationError);

  useEffect(() => {
    if (!client) return;
    const { data: { subscription } } = client.auth.onAuthStateChange((_event, nextSession) => {
      setSession(nextSession);
      setReady(true);
    });
    void client.auth.getSession().then(({ data, error }) => {
      if (!error) setSession(data.session);
      setReady(true);
    }).catch(() => setReady(true));
    return () => subscription.unsubscribe();
  }, [client]);

  const userId = session?.user.id;
  const workspace = useMemo(() => {
    if (!client) return undefined;
    return new LiveWorkspace(async () => {
      const { data, error } = await client.auth.getSession();
      if (
        error
        || !data.session?.access_token
        || data.session.user.id !== userId
      ) {
        throw new Error("Sign in again to continue.");
      }
      return data.session.access_token;
    });
  }, [client, userId]);

  if (!ready) return <p className="auth-loading" role="status">Loading your sign-in session…</p>;
  if (configurationError) {
    return <SignInShell><p role="alert">Live mode needs the Supabase URL and publishable key configured in the local environment.</p></SignInShell>;
  }
  if (!session || !client || !workspace) {
    return <SignInForm client={client ?? undefined} />;
  }
  return (
    <Workspace
      key={session.user.id}
      adapter={workspace}
      onSignOut={() => { void client.auth.signOut({ scope: "local" }); }}
    />
  );
}

function SignInForm({ client }: { client?: SupabaseClient }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!client || pending) return;
    setPending(true);
    setError("");
    try {
      const result = await client.auth.signInWithPassword({ email, password });
      if (result.error) setError("Sign in failed. Check your email and password, then retry.");
    } catch {
      setError("Sign in failed. Check your connection, then retry.");
    } finally {
      setPending(false);
    }
  }

  return (
    <SignInShell>
      <h1>Sign in to CareerLensAI</h1>
      <p>Use your account to open your private career workspace.</p>
      <form className="auth-form" onSubmit={(event) => { void submit(event); }}>
        <label className="form-label" htmlFor="sign-in-email">Email</label>
        <input
          id="sign-in-email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <label className="form-label" htmlFor="sign-in-password">Password</label>
        <input
          id="sign-in-password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        {error && <p className="inline-error" role="alert">{error}</p>}
        <Button type="submit" className="w-full justify-center" variant="primary" disabled={pending || !client}>
          {pending ? "Signing in…" : "Sign in"}
        </Button>
      </form>
    </SignInShell>
  );
}

function SignInShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="auth-shell">
      <header className="workspace-header">
        <div className="workspace-brand">
          <span className="brand-mark" aria-hidden="true"><ScanLine size={20} /></span>
          <span>CareerLens<span className="brand-suffix">AI</span></span>
        </div>
        <p className="workspace-caption">Career intelligence workspace</p>
      </header>
      <main className="auth-card">{children}</main>
    </div>
  );
}
