"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import type { CodespaceStatus } from "@/types/codespace";

type Phase = "idle" | "stopping" | "stopped";

function confirmText(status: CodespaceStatus): string {
  const { busy } = status;
  const lines: string[] = [];
  if (busy.local_renders > 0 || busy.batch_items > 0) {
    lines.push("A render is running on this computer. It will be lost if you stop now.");
  }
  if (busy.github_renders > 0) {
    lines.push("Renders on GitHub keep going, and the app follows them again after you start the Codespace.");
  }
  lines.push(
    "Stop this Codespace? The app, the API and the model go offline. Your files and projects are kept. " +
      "You start it again from github.com/codespaces.",
  );
  return lines.join("\n\n");
}

/** Stops the GitHub Codespace the API runs in. It does not appear anywhere else. */
export function StopCodespace() {
  const [status, setStatus] = useState<CodespaceStatus | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .codespaceStatus()
      .then((next) => active && setStatus(next))
      .catch(() => {
        // The API is offline or too old to know this: no button.
      });
    return () => {
      active = false;
    };
  }, []);

  if (!status?.available) return null;

  async function stop() {
    setMessage(null);
    let current: CodespaceStatus;
    try {
      current = await api.codespaceStatus();
      setStatus(current);
    } catch (error) {
      setMessage(error instanceof ApiError ? error.message : "Could not reach the API.");
      return;
    }
    if (!current.can_stop) {
      setMessage(
        `To stop the Codespace from here, set ${current.missing.join(", ")} in apps/api/.env and restart the API. ` +
          "The token needs the Codespaces lifecycle admin permission (read and write) for this repository.",
      );
      return;
    }
    if (!window.confirm(confirmText(current))) return;
    const force = current.busy.local_renders > 0 || current.busy.batch_items > 0;
    setPhase("stopping");
    try {
      await api.stopCodespace(force);
      setPhase("stopped");
    } catch (error) {
      setPhase("idle");
      setMessage(error instanceof ApiError ? error.message : "The Codespace could not be stopped.");
    }
  }

  return (
    <>
      <Button variant="secondary" size="sm" onClick={stop} disabled={phase !== "idle"}>
        {phase === "idle" ? "Stop Codespace" : phase === "stopping" ? "Stopping" : "Stopped"}
      </Button>
      {phase === "stopped" || message ? (
        <div
          role={phase === "stopped" ? "status" : "alert"}
          className="fixed inset-x-6 top-4 z-50 mx-auto max-w-md space-y-3 border border-black bg-white p-4 text-sm"
        >
          {phase === "stopped" ? (
            <>
              <p>
                The Codespace is stopping. This page will stop answering in a moment. To use the app again, start the
                Codespace from GitHub.
              </p>
              <a href={status.url} target="_blank" rel="noreferrer" className="font-medium underline underline-offset-4">
                Open Codespaces on GitHub
              </a>
            </>
          ) : (
            <>
              <p>{message}</p>
              <button type="button" onClick={() => setMessage(null)} className="font-medium underline underline-offset-4">
                Close
              </button>
            </>
          )}
        </div>
      ) : null}
    </>
  );
}
