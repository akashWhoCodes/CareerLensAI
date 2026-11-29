import { Workspace } from "@/components/workspace";
import { LiveApp } from "@/components/live-app";

export default function Page() {
  return process.env.NEXT_PUBLIC_WORKSPACE_MODE === "live"
    ? <LiveApp />
    : <Workspace />;
}
