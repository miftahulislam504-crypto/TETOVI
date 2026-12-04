"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { cn } from "@/lib/cn";
import type { CheckStatus, SystemCheckReport } from "@/types/system";

const STATUS_WORD: Record<CheckStatus, string> = { ok: "OK", warn: "Optional", fail: "Problem" };

/** Filled dot: fine. Hollow dot: something to look at. */
function Dot({ filled }: { filled: boolean }) {
  return (
    <span
      aria-hidden="true"
      className={cn("mt-1.5 h-2 w-2 shrink-0 rounded-full border border-black", filled ? "bg-black" : "bg-white")}
    />
  );
}

/**
 * The bar under the header: is everything the app needs in place? Collapsed to one line when all is well; open,
 * with what to do about each problem, when something that must work does not.
 */
export function SystemCheck() {
  const [report, setReport] = useState<SystemCheckReport | null>(null);
  const [offline, setOffline] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  // null: decide from the result (open when something is wrong).
  const [expanded, setExpanded] = useState<boolean | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setReport(await api.systemCheck());
      setOffline(null);
    } catch (err) {
      setReport(null);
      setOffline(err instanceof Error ? err.message : "The API did not answer.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading && !report && !offline) return null;

  const problem = offline !== null || (report !== null && !report.ok);
  const open = expanded ?? problem;
  const summary = offline
    ? "The API is not answering."
    : report && !report.ok
      ? `System check: ${report.failed} problem${report.failed === 1 ? "" : "s"} to fix.`
      : report && report.warnings > 0
        ? `System check passed. ${report.warnings} optional item${report.warnings === 1 ? "" : "s"} not set up.`
        : "System check passed.";

  return (
    <section
      aria-label="System check"
      className={cn("border-b bg-white", problem ? "border-black" : "border-neutral-200")}
    >
      <div className="mx-auto max-w-4xl px-6 py-3">
        <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
          <p role={problem ? "alert" : "status"} className={cn("flex items-center gap-2 text-sm", problem ? "font-medium" : "text-neutral-600")}>
            <span
              aria-hidden="true"
              className={cn("h-2 w-2 rounded-full border border-black", problem ? "bg-white" : "bg-black")}
            />
            {summary}
          </p>
          <div className="flex items-center gap-4">
            <button
              type="button"
              onClick={() => setExpanded(!open)}
              aria-expanded={open}
              className="text-sm text-neutral-600 underline-offset-4 hover:text-black hover:underline"
            >
              {open ? "Hide details" : "Details"}
            </button>
            <Button variant="secondary" size="sm" onClick={() => void load()} disabled={loading}>
              {loading ? "Checking" : "Check again"}
            </Button>
          </div>
        </div>

        {open ? (
          <div className="mt-4 space-y-4 pb-2">
            {offline ? (
              <div className="space-y-1 text-sm">
                <p>{offline}</p>
                <p className="text-neutral-600">
                  Start the API (<code>uvicorn app.main:app --reload --env-file .env</code> in <code>apps/api</code>). In a
                  Codespace, make port 8000 public and check that <code>NEXT_PUBLIC_API_URL</code> in{" "}
                  <code>apps/web/.env.local</code> is its address (see <code>docs/codespaces.md</code>).
                </p>
              </div>
            ) : null}
            <ul className="space-y-3">
              {report?.checks.map((check) => (
                <li key={check.id} className="flex gap-3 text-sm">
                  <Dot filled={check.status === "ok"} />
                  <div className="space-y-0.5">
                    <p>
                      <span className="font-medium">{check.label}</span>
                      <span className="text-neutral-500"> ({STATUS_WORD[check.status]})</span>
                    </p>
                    <p className="text-neutral-600">{check.detail}</p>
                    {check.status !== "ok" && check.fix ? <p>What to do: {check.fix}</p> : null}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </section>
  );
}
