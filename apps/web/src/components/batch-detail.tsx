"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Bar, BATCH_STATUS, EXECUTOR_LABEL, ITEM_STATUS, QUALITY_LABEL } from "@/components/batch-bits";
import { Button, buttonClasses } from "@/components/ui/button";
import { ApiError, api, files } from "@/lib/api";
import { formatBytes, formatDate, humanize } from "@/lib/format";
import { batchIsActive, type Batch, type BatchItem } from "@/types/batch";

function itemDetail(item: BatchItem): string | null {
  if (item.status === "running" && item.job) {
    return `${humanize(item.job.stage)}, ${Math.round(item.job.progress * 100)}%`;
  }
  if (item.status === "running") return "Waiting for its turn on this project";
  return null;
}

function ItemRow({ item }: { item: BatchItem }) {
  const detail = itemDetail(item);
  const video = item.job?.files.find((file) => file.name === "video.mp4") ?? null;
  return (
    <li className="space-y-2 py-5">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between sm:gap-8">
        <Link href={`/projects/${item.project_id}`} className="text-lg font-medium underline-offset-4 hover:underline">
          {item.position}. {item.project_title}
        </Link>
        <span className="text-sm text-neutral-600">{ITEM_STATUS[item.status]}</span>
      </div>
      {detail ? <p className="text-sm text-neutral-600">{detail}</p> : null}
      {item.error ? (
        <p className="text-sm text-neutral-700" role={item.status === "failed" ? "alert" : undefined}>
          {item.error}
        </p>
      ) : null}
      {item.status === "succeeded" && item.job && video ? (
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 text-sm">
          <a href={files.renderFile(item.job.id, "video.mp4", true)} className={buttonClasses("secondary", "sm")}>
            Download MP4
          </a>
          <span className="text-neutral-500">{formatBytes(video.bytes)}</span>
          {item.job.video ? (
            <span className="text-neutral-500">
              {item.job.video.width} x {item.job.video.height}
            </span>
          ) : null}
        </div>
      ) : null}
      {item.status === "running" && item.job ? <Bar value={item.job.progress} label={`${item.project_title} progress`} /> : null}
    </li>
  );
}

export function BatchDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [batch, setBatch] = useState<Batch | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [acting, setActing] = useState(false);

  const active = batch !== null && batchIsActive(batch.status);

  useEffect(() => {
    let live = true;
    let timer: number | undefined;
    async function poll() {
      try {
        const data = await api.getBatch(id);
        if (!live) return;
        setBatch(data);
        setLoadError(null);
        if (batchIsActive(data.status)) timer = window.setTimeout(() => void poll(), 2000);
      } catch (err) {
        if (!live) return;
        setLoadError(err instanceof ApiError && err.status === 404 ? "This batch does not exist." : (err as Error).message);
      }
    }
    void poll();
    return () => {
      live = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [id]);

  async function stop() {
    if (!window.confirm("Stop this batch? The render that is running is stopped and the rest are not started.")) return;
    setActionError(null);
    setActing(true);
    try {
      setBatch(await api.cancelBatch(id));
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "The batch could not be stopped.");
    } finally {
      setActing(false);
    }
  }

  async function renderTheRest() {
    setActionError(null);
    setActing(true);
    try {
      const next = await api.retryBatch(id);
      router.push(`/batches/${next.id}`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "The batch could not be started again.");
      setActing(false);
    }
  }

  if (loadError) {
    return (
      <div role="alert" className="space-y-4 border border-black p-6">
        <p>{loadError}</p>
        <Link href="/batches" className={buttonClasses("secondary", "sm")}>
          Back to batches
        </Link>
      </div>
    );
  }
  if (!batch) {
    return (
      <p className="text-neutral-500" role="status">
        Loading batch
      </p>
    );
  }

  const unfinished = batch.counts.failed + batch.counts.cancelled + batch.counts.skipped;
  const settled = batch.total - batch.counts.queued - batch.counts.running;
  return (
    <div className="space-y-10">
      <div className="space-y-3">
        <Link href="/batches" className="text-sm text-neutral-600 underline-offset-4 hover:text-black hover:underline">
          All batches
        </Link>
        <h1 className="text-4xl font-semibold tracking-tight">{batch.name}</h1>
        <p className="flex flex-wrap gap-x-6 text-sm text-neutral-600">
          <span>{BATCH_STATUS[batch.status]}</span>
          <span>{QUALITY_LABEL[batch.quality]}</span>
          <span>{EXECUTOR_LABEL[batch.executor]}</span>
          <span>{formatDate(batch.created_at)}</span>
        </p>
      </div>

      <div className="space-y-3">
        <Bar value={batch.progress} label="Batch progress" />
        <p className="text-sm text-neutral-600" role="status">
          {settled} of {batch.total} settled: {batch.counts.succeeded} done
          {batch.counts.failed > 0 ? `, ${batch.counts.failed} failed` : ""}
          {batch.counts.skipped > 0 ? `, ${batch.counts.skipped} skipped` : ""}
          {batch.counts.cancelled > 0 ? `, ${batch.counts.cancelled} stopped` : ""}.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        {active ? (
          <Button variant="secondary" onClick={() => void stop()} disabled={acting || batch.cancel_requested}>
            {batch.cancel_requested ? "Stopping" : "Stop batch"}
          </Button>
        ) : unfinished > 0 ? (
          <Button onClick={() => void renderTheRest()} disabled={acting}>
            Render the rest again
          </Button>
        ) : null}
      </div>

      {actionError ? (
        <p role="alert" className="border border-black px-4 py-3 text-sm">
          {actionError}
        </p>
      ) : null}

      <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
        {batch.items.map((item) => (
          <ItemRow key={item.position} item={item} />
        ))}
      </ul>
    </div>
  );
}
