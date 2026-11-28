"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Bar, BATCH_STATUS, EXECUTOR_LABEL, QUALITY_LABEL } from "@/components/batch-bits";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/fields";
import { api } from "@/lib/api";
import { LANGUAGE_LABEL, STATUS_LABEL, formatDate } from "@/lib/format";
import { batchIsActive, type BatchSummary } from "@/types/batch";
import type { ProjectSummary } from "@/types/project";
import type { Executor, QualityId } from "@/types/render";

export function BatchNew() {
  const router = useRouter();
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [batches, setBatches] = useState<BatchSummary[] | null>(null);
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  const [quality, setQuality] = useState<QualityId>("standard");
  const [executor, setExecutor] = useState<Executor>("local");
  const [name, setName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .listProjects()
      .then((data) => active && setProjects(data))
      .catch((err: Error) => active && setError(err.message));
    return () => {
      active = false;
    };
  }, []);

  const loadBatches = useCallback(() => {
    api
      .listBatches()
      .then(setBatches)
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(() => {
    loadBatches();
  }, [loadBatches]);

  // Keep the list of batches current while one is still rendering.
  const anyActive = (batches ?? []).some((batch) => batchIsActive(batch.status));
  useEffect(() => {
    if (!anyActive) return;
    const timer = window.setInterval(loadBatches, 3000);
    return () => window.clearInterval(timer);
  }, [anyActive, loadBatches]);

  const selectedIds = (projects ?? []).filter((project) => chosen[project.id]).map((project) => project.id);

  function toggle(id: string) {
    setChosen((current) => ({ ...current, [id]: !current[id] }));
  }

  function chooseApproved() {
    const next: Record<string, boolean> = {};
    for (const project of projects ?? []) if (project.status === "approved") next[project.id] = true;
    setChosen(next);
  }

  async function start() {
    setError(null);
    setSubmitting(true);
    try {
      const batch = await api.createBatch({
        project_ids: selectedIds,
        quality,
        executor,
        name: name.trim() === "" ? null : name.trim(),
      });
      router.push(`/batches/${batch.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "The batch could not be started.");
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-12">
      <section className="space-y-6" aria-labelledby="new-batch-heading">
        <div className="space-y-2">
          <h2 id="new-batch-heading" className="text-xl font-semibold">
            New batch
          </h2>
          <p className="max-w-prose text-sm text-neutral-600">
            The projects are rendered one after another, in the order listed. A project that is not ready is skipped,
            with the reason, and a project that fails does not stop the others.
          </p>
        </div>

        {projects === null ? (
          <p className="text-neutral-500" role="status">
            Loading projects
          </p>
        ) : projects.length === 0 ? (
          <p className="text-neutral-600">There are no projects yet.</p>
        ) : (
          <div className="space-y-3">
            <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
              {projects.map((project) => (
                <li key={project.id}>
                  <label className="flex cursor-pointer items-baseline gap-4 px-2 py-4 transition-colors duration-200 hover:bg-neutral-50">
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-black"
                      checked={chosen[project.id] === true}
                      onChange={() => toggle(project.id)}
                    />
                    <span className="flex-1 text-base font-medium">{project.title}</span>
                    <span className="flex flex-wrap gap-x-4 text-sm text-neutral-500">
                      <span>{LANGUAGE_LABEL[project.language]}</span>
                      <span>{project.aspect_ratio}</span>
                      <span>{STATUS_LABEL[project.status] ?? project.status}</span>
                    </span>
                  </label>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap gap-3">
              <Button variant="ghost" size="sm" onClick={chooseApproved}>
                Choose approved projects
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setChosen({})} disabled={selectedIds.length === 0}>
                Clear
              </Button>
            </div>
          </div>
        )}

        <div className="grid gap-8 sm:grid-cols-3">
          <Field label="Quality" htmlFor="batch-quality">
            <Select id="batch-quality" value={quality} onChange={(e) => setQuality(e.target.value as QualityId)}>
              {(Object.keys(QUALITY_LABEL) as QualityId[]).map((key) => (
                <option key={key} value={key}>
                  {QUALITY_LABEL[key]}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Render on" htmlFor="batch-executor">
            <Select id="batch-executor" value={executor} onChange={(e) => setExecutor(e.target.value as Executor)}>
              {(Object.keys(EXECUTOR_LABEL) as Executor[]).map((key) => (
                <option key={key} value={key}>
                  {EXECUTOR_LABEL[key]}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Name" htmlFor="batch-name" hint="Optional.">
            <Input id="batch-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
          </Field>
        </div>

        {error ? (
          <p role="alert" className="border border-black px-4 py-3 text-sm">
            {error}
          </p>
        ) : null}

        <Button onClick={() => void start()} disabled={submitting || selectedIds.length === 0}>
          {submitting
            ? "Starting"
            : selectedIds.length === 0
              ? "Choose projects to render"
              : `Render ${selectedIds.length} ${selectedIds.length === 1 ? "project" : "projects"}`}
        </Button>
      </section>

      <section className="space-y-4" aria-labelledby="recent-batches-heading">
        <h2 id="recent-batches-heading" className="text-xl font-semibold">
          Recent batches
        </h2>
        {batches === null ? (
          <p className="text-neutral-500" role="status">
            Loading batches
          </p>
        ) : batches.length === 0 ? (
          <p className="text-neutral-600">No batches yet.</p>
        ) : (
          <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
            {batches.map((batch) => (
              <li key={batch.id}>
                <Link
                  href={`/batches/${batch.id}`}
                  className="block space-y-3 px-2 py-5 transition-colors duration-200 hover:bg-neutral-50"
                >
                  <span className="flex flex-col gap-1 sm:flex-row sm:items-baseline sm:justify-between sm:gap-8">
                    <span className="text-lg font-medium">{batch.name}</span>
                    <span className="flex flex-wrap gap-x-5 text-sm text-neutral-500">
                      <span>{BATCH_STATUS[batch.status]}</span>
                      <span>{batch.total} {batch.total === 1 ? "project" : "projects"}</span>
                      <span>{QUALITY_LABEL[batch.quality]}</span>
                      <span>{formatDate(batch.created_at)}</span>
                    </span>
                  </span>
                  <Bar value={batch.progress} label={`${batch.name} progress`} />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
