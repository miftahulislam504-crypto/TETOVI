import Link from "next/link";
import { buttonClasses } from "@/components/ui/button";
import { LlmStatus } from "@/components/llm-status";

export function SiteHeader() {
  return (
    <header className="border-b border-neutral-200">
      <div className="mx-auto flex max-w-4xl items-center justify-between px-6 py-5">
        <Link href="/" className="text-lg font-semibold tracking-tight">
          Story to Video
        </Link>
        <div className="flex items-center gap-6">
          <LlmStatus />
          <Link href="/batches" className="text-sm text-neutral-600 transition-colors duration-200 hover:text-black">
            Batches
          </Link>
          <Link href="/projects/new" className={buttonClasses("primary", "sm")}>
            New project
          </Link>
        </div>
      </div>
    </header>
  );
}
