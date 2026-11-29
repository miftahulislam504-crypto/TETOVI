import Link from "next/link";
import { buttonClasses } from "@/components/ui/button";
import { LlmStatus } from "@/components/llm-status";
import { StopCodespace } from "@/components/stop-codespace";

export function SiteHeader() {
  return (
    <header className="border-b border-neutral-200">
      <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-y-3 px-6 py-5">
        <Link href="/" className="text-lg font-semibold tracking-tight">
          Story to Video
        </Link>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <LlmStatus />
          <Link href="/batches" className="text-sm text-neutral-600 transition-colors duration-200 hover:text-black">
            Batches
          </Link>
          <Link href="/projects/new" className={buttonClasses("primary", "sm")}>
            New project
          </Link>
          <StopCodespace />
        </div>
      </div>
    </header>
  );
}
