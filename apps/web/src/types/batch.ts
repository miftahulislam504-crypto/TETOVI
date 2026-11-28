// Mirrors apps/api/app/schemas/batch.py. Keep the two in sync.
import type { Executor, QualityId, RenderJob } from "./render";

export type BatchItemStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "skipped";
export type BatchStatus = "queued" | "running" | "succeeded" | "partial" | "failed" | "cancelled";

export interface BatchCounts {
  queued: number;
  running: number;
  succeeded: number;
  failed: number;
  cancelled: number;
  /** Not ready when the batch was made; the reason is on the item. */
  skipped: number;
}

export interface BatchItem {
  position: number;
  project_id: string;
  project_title: string;
  status: BatchItemStatus;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  job_id: string | null;
  /** Filled in when one batch is read, not in the list. */
  job: RenderJob | null;
}

export interface BatchSummary {
  id: string;
  name: string;
  quality: QualityId;
  executor: Executor;
  status: BatchStatus;
  created_at: string;
  cancel_requested: boolean;
  total: number;
  counts: BatchCounts;
  /** 0 to 1 over all items. */
  progress: number;
}

export interface Batch extends BatchSummary {
  items: BatchItem[];
}

export interface BatchInput {
  project_ids: string[];
  quality: QualityId;
  executor: Executor;
  name?: string | null;
}

export function batchIsActive(status: BatchStatus): boolean {
  return status === "queued" || status === "running";
}
