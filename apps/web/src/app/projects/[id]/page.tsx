"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ProgressLine } from "@/components/progress-line";
import { RenderStudio } from "@/components/render-studio";
import { SaveTemplate } from "@/components/save-template";
import { StoryboardView } from "@/components/storyboard-view";
import { VisualStudio } from "@/components/visual-studio";
import { VoiceStudio } from "@/components/voice-studio";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { LANGUAGE_LABEL, STATUS_LABEL } from "@/lib/format";
import type { Project } from "@/types/project";
import type { Character, Scene } from "@/types/story";

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [project, setProject] = useState<Project | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [approving, setApproving] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .getProject(id)
      .then((data) => active && setProject(data))
      .catch((err: Error) =>
        active && setLoadError(err instanceof ApiError && err.status === 404 ? "This project does not exist." : err.message),
      );
    return () => {
      active = false;
    };
  }, [id]);

  async function generateStoryboard() {
    if (
      project?.storyboard &&
      !window.confirm("Regenerating replaces the current storyboard, including your edits and its approval. Continue?")
    ) {
      return;
    }
    setActionError(null);
    setWarnings([]);
    setAnalyzing(true);
    try {
      const { storyboard, warnings: problems } = await api.analyzeStory(id);
      setProject((current) => (current ? { ...current, storyboard, status: "analyzed" } : current));
      setWarnings(problems);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "The storyboard could not be generated.");
    } finally {
      setAnalyzing(false);
    }
  }

  // The editors show a failed save themselves, so these let the error propagate.
  async function saveScene(scene: Scene) {
    setProject(await api.updateScene(id, scene));
    setWarnings([]);
  }

  async function saveCharacter(character: Character) {
    setProject(await api.updateCharacter(id, character));
    setWarnings([]);
  }

  async function approveStoryboard() {
    setActionError(null);
    setApproving(true);
    try {
      setProject(await api.approveStoryboard(id));
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "The storyboard could not be approved.");
    } finally {
      setApproving(false);
    }
  }

  async function deleteProject() {
    if (!window.confirm("Delete this project? This cannot be undone.")) return;
    try {
      await api.deleteProject(id);
      router.push("/");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "The project could not be deleted.");
    }
  }

  if (loadError) {
    return (
      <div role="alert" className="space-y-4 border border-black p-6">
        <p>{loadError}</p>
        <Link href="/" className="text-sm underline underline-offset-4">
          Back to projects
        </Link>
      </div>
    );
  }
  if (!project) {
    return (
      <p className="text-neutral-500" role="status">
        Loading project
      </p>
    );
  }

  return (
    <div className="space-y-14">
      <div className="space-y-6">
        <Link href="/" className="text-sm text-neutral-600 transition-colors hover:text-black">
          Projects
        </Link>
        <div className="flex flex-col gap-6 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-3">
            <h1 className="text-4xl font-semibold tracking-tight">{project.title}</h1>
            <p className="flex flex-wrap gap-x-6 text-sm text-neutral-500">
              <span>{LANGUAGE_LABEL[project.language]}</span>
              <span>{project.aspect_ratio}</span>
              <span>{STATUS_LABEL[project.status] ?? project.status}</span>
              {project.target_duration_seconds ? <span>Target {project.target_duration_seconds} s</span> : null}
            </p>
          </div>
          <div className="flex shrink-0 gap-3">
            <Button onClick={generateStoryboard} disabled={analyzing}>
              {analyzing ? "Generating" : project.storyboard ? "Regenerate storyboard" : "Generate storyboard"}
            </Button>
            <Button variant="secondary" onClick={deleteProject} disabled={analyzing}>
              Delete
            </Button>
          </div>
        </div>

        {analyzing ? (
          <ProgressLine label="Analyzing the story. A local model can take a minute or more." />
        ) : null}
        {actionError ? (
          <p role="alert" className="border border-black px-4 py-3 text-sm">
            {actionError}
          </p>
        ) : null}
        {warnings.length > 0 ? (
          <div role="status" className="space-y-2 border border-neutral-300 px-4 py-3 text-sm">
            <p className="font-medium">The model left these problems unfixed. Correct them in the editor below.</p>
            <ul className="list-disc space-y-1 pl-5 text-neutral-700">
              {warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>

      <section className="space-y-4">
        <h2 className="text-2xl font-semibold">Story</h2>
        <p className="max-w-prose whitespace-pre-wrap font-serif leading-relaxed text-neutral-900">
          {project.story_text}
        </p>
      </section>

      {project.storyboard ? (
        <section className="space-y-8">
          <div className="flex items-center justify-between gap-6">
            <h2 className="text-2xl font-semibold">Storyboard</h2>
            {project.status === "approved" ? (
              <p className="text-sm text-neutral-600">Approved. Any edit withdraws the approval.</p>
            ) : (
              <Button onClick={approveStoryboard} disabled={approving || analyzing}>
                {approving ? "Approving" : "Approve storyboard"}
              </Button>
            )}
          </div>
          <StoryboardView
            story={project.storyboard}
            ratio={project.aspect_ratio}
            onSaveScene={saveScene}
            onSaveCharacter={saveCharacter}
          />
        </section>
      ) : null}

      {project.storyboard ? (
        <section className="space-y-8">
          <h2 className="text-2xl font-semibold">Voice</h2>
          <VoiceStudio project={project} onProjectChange={setProject} />
        </section>
      ) : null}

      {project.storyboard ? (
        <section className="space-y-8">
          <h2 className="text-2xl font-semibold">Visuals</h2>
          <VisualStudio project={project} />
        </section>
      ) : null}

      {project.storyboard ? (
        <section className="space-y-8">
          <h2 className="text-2xl font-semibold">Video</h2>
          <RenderStudio project={project} />
        </section>
      ) : null}

      <section className="space-y-8">
        <h2 className="text-2xl font-semibold">Template</h2>
        <SaveTemplate projectId={project.id} />
      </section>
    </div>
  );
}
