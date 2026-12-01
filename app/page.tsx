// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { Workspace } from "@/components/workspace";
import { LiveApp } from "@/components/live-app";

export default function Page() {
  return process.env.NEXT_PUBLIC_WORKSPACE_MODE === "live"
    ? <LiveApp />
    : <Workspace />;
}
