"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Button, buttonClasses } from "@/components/ui/button";
import { API_URL, api } from "@/lib/api";
import { LANGUAGE_LABEL, STATUS_LABEL, formatDate } from "@/lib/format";
import type { ProjectSummary } from "@/types/project";

export default function DashboardPage() {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    setProjects(null);
    api
      .listProjects()
      .then(setProjects)
      .catch((err: Error) => setError(err.message));
  }, []);

  useEffect(load, [load]);

  return (
    <div className="space-y-10">
      <div className="space-y-2">
        <h1 className="text-4xl font-semibold tracking-tight">Projects</h1>
        <p className="text-neutral-600">Turn a story into a narrated 2D video.</p>
      </div>

      {error ? (
        <div role="alert" className="space-y-4 border border-black p-6">
          <p>{error}</p>
          <p className="text-sm text-neutral-600">The app expects the API at {API_URL}.</p>
          <Button variant="secondary" size="sm" onClick={load}>
            Try again
          </Button>
        </div>
      ) : projects === null ? (
        <p className="text-neutral-500" role="status">
          Loading projects
        </p>
      ) : projects.length === 0 ? (
        <div className="space-y-5 border-y border-neutral-200 py-14">
          <p className="text-xl font-medium">No projects yet.</p>
          <p className="max-w-prose text-neutral-600">
            Create a project, paste a story in Bengali or English, and generate a storyboard.
          </p>
          <Link href="/projects/new" className={buttonClasses("primary")}>
            Create project
          </Link>
        </div>
      ) : (
        <ul className="divide-y divide-neutral-200 border-y border-neutral-200">
          {projects.map((project) => (
            <li key={project.id}>
              <Link
                href={`/projects/${project.id}`}
                className="flex flex-col gap-1 px-2 py-6 transition-colors duration-200 hover:bg-neutral-50 sm:flex-row sm:items-baseline sm:justify-between sm:gap-8"
              >
                <span className="text-xl font-medium">{project.title}</span>
                <span className="flex flex-wrap gap-x-6 text-sm text-neutral-500">
                  <span>{LANGUAGE_LABEL[project.language]}</span>
                  <span>{project.aspect_ratio}</span>
                  <span>{STATUS_LABEL[project.status] ?? project.status}</span>
                  <span>{formatDate(project.updated_at)}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
