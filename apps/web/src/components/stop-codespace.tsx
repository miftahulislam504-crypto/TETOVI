"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import type { CodespaceStatus } from "@/types/codespace";

type Phase = "idle" | "stopping" | "stopped";

/** What the API says stopping would lose, when it refused for that reason (409 with the list in `detail.busy`). */
function busyFrom(err: unknown): string[] {
  if (!(err instanceof ApiError) || err.status !== 409) return [];
  const busy = (err.detail as { busy?: unknown } | null)?.busy;
  return Array.isArray(busy) ? busy.map(String) : [];
}

/**
 * A slim bar, shown only inside a Codespace: stop the machine from the page, so it stops using free hours.
 * The API refuses while work would be lost; the person can still stop it after reading what would be lost.
 */
export function StopCodespace() {
  const [status, setStatus] = useState<CodespaceStatus | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setStatus(await api.codespaceStatus());
    } catch {
      // The API is not answering: the system check bar says so. There is nothing to stop from here.
      setStatus(null);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function stop(force: boolean) {
    setError(null);
    setPhase("stopping");
    try {
      await api.stopCodespace(force);
      setPhase("stopped");
    } catch (err) {
      setPhase("idle");
      const busy = busyFrom(err);
      // Something started after the page last looked: ask again, now with the list.
      if (busy.length > 0 && !force) {
        void load();
        const list = busy.map((reason) => `- ${reason}`).join("\n");
        if (window.confirm(`Stopping now would lose work:\n\n${list}\n\nStop the Codespace anyway?`)) await stop(true);
        return;
      }
      setError(err instanceof Error ? err.message : "The Codespace could not be stopped.");
    }
  }

  async function onStopClick() {
    setError(null);
    let current = status;
    try {
      // Look again first: a render may have started since the page loaded.
      current = await api.codespaceStatus();
      setStatus(current);
    } catch {
      // The stop request below will say what is wrong.
    }
    const busy = current?.busy ?? [];
    const question =
      busy.length > 0
        ? `Stopping now would lose work:\n\n${busy.map((reason) => `- ${reason}`).join("\n")}\n\nStop the Codespace anyway?`
        : "Stop this Codespace? The API and this page end with it. To work again, start it from github.com/codespaces.";
    if (!window.confirm(question)) return;
    await stop(busy.length > 0);
  }

  // Not in a Codespace (or the API is offline): no button.
  if (!status || !status.in_codespace) return null;

  return (
    <section aria-label="Codespace" className="border-b border-neutral-200 bg-white">
      <div className="mx-auto max-w-4xl px-6 py-3">
        {phase === "stopped" ? (
          <p role="status" className="text-sm">
            The Codespace is stopping. This page will stop answering in a moment. To work again, start it from
            github.com/codespaces.
          </p>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
            <p className="text-sm text-neutral-600">
              Codespace <code>{status.name}</code> keeps using your free hours until it is stopped.
            </p>
            {status.can_stop ? (
              <Button variant="secondary" size="sm" onClick={() => void onStopClick()} disabled={phase === "stopping"}>
                {phase === "stopping" ? "Stopping" : "Stop Codespace"}
              </Button>
            ) : null}
          </div>
        )}
        {phase !== "stopped" && !status.can_stop && status.message ? (
          <p className="mt-2 text-sm">{status.message}</p>
        ) : null}
        {error ? (
          <p role="alert" className="mt-2 text-sm font-medium">
            {error}
          </p>
        ) : null}
      </div>
    </section>
  );
}
