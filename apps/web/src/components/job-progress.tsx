import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";
import type { Job } from "@/types/project";

interface Props {
  job: Job;
  /** Stop the job. Leave out when it cannot be stopped. */
  onCancel?: () => void;
  cancelling?: boolean;
  className?: string;
}

/** How far a background job has got: a bar, what it is doing now, and a Stop button. */
export function JobProgress({ job, onCancel, cancelling = false, className }: Props) {
  const waiting = job.status === "queued";
  const percent = Math.round(Math.max(0, Math.min(1, job.progress)) * 100);
  const text = waiting ? "Waiting for another job to finish." : job.message || "Working";
  const stopping = cancelling || job.cancel_requested;
  return (
    <div role="status" aria-live="polite" className={cn("space-y-3", className)}>
      <div
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={waiting ? 0 : percent}
        className="relative h-0.5 w-full overflow-hidden bg-neutral-200"
      >
        <div
          className="absolute inset-y-0 left-0 bg-black transition-[width] duration-500"
          style={{ width: `${waiting ? 0 : percent}%` }}
        />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <p className="text-sm text-neutral-600">
          {stopping ? "Stopping. " : ""}
          {text}
          {waiting ? "" : ` (${percent}%)`}
        </p>
        {onCancel ? (
          <Button variant="secondary" size="sm" onClick={onCancel} disabled={stopping}>
            {stopping ? "Stopping" : "Stop"}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
