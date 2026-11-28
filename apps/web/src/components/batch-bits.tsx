import type { BatchItemStatus, BatchStatus } from "@/types/batch";
import type { Executor, QualityId } from "@/types/render";

export const BATCH_STATUS: Record<BatchStatus, string> = {
  queued: "Waiting",
  running: "Rendering",
  succeeded: "Finished",
  partial: "Finished with problems",
  failed: "Failed",
  cancelled: "Stopped",
};

export const ITEM_STATUS: Record<BatchItemStatus, string> = {
  queued: "Waiting",
  running: "Rendering",
  succeeded: "Done",
  failed: "Failed",
  cancelled: "Stopped",
  skipped: "Skipped",
};

export const QUALITY_LABEL: Record<QualityId, string> = {
  preview: "Preview (360p)",
  standard: "Standard (720p)",
  final: "Final (1080p)",
};

export const EXECUTOR_LABEL: Record<Executor, string> = {
  local: "This computer",
  github: "GitHub Actions",
};

/** A thin bar showing how far along something is, from 0 to 1. */
export function Bar({ value, label }: { value: number; label: string }) {
  const percent = Math.max(0, Math.min(100, Math.round(value * 100)));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      className="h-px w-full bg-neutral-200"
    >
      <div className="h-px bg-black transition-[width] duration-500" style={{ width: `${percent}%` }} />
    </div>
  );
}
