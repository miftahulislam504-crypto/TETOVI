"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { JobProgress } from "@/components/job-progress";
import { ProjectSteps } from "@/components/project-steps";
import { RenderStudio } from "@/components/render-studio";
import { SaveTemplate } from "@/components/save-template";
import { StoryboardView } from "@/components/storyboard-view";
import { VisualStudio } from "@/components/visual-studio";
import { VoiceStudio } from "@/components/voice-studio";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { LANGUAGE_LABEL, STATUS_LABEL, formatSeconds } from "@/lib/format";
import { projectSteps } from "@/lib/steps";
import { JOB_FINISHED } from "@/types/project";
import type { Job, Project, StoryboardCheck, StoryStats } from "@/types/project";
import type { Character, Scene } from "@/types/story";

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [project, setProject] = useState<Project | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  // The analysis runs in the background; this is the job whose progress is shown.
  const [job, setJob] = useState<Job | null>(null);
  const [cancelling, setCancelling] = useState(false);
  const [stats, setStats] = useState<StoryStats | null>(null);
  // What stops the storyboard from being approved. Null until it has been read.
  const [check, setCheck] = useState<StoryboardCheck | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [approving, setApproving] = useState(false);
  const analyzing = job !== null && !JOB_FINISHED.includes(job.status);
  const followedId = analyzing ? job.id : null;
  const finishedKey = job !== null && JOB_FINISHED.includes(job.status) ? `${job.id}:${job.status}` : null;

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

  // Read what stops the storyboard from being approved, again after every edit or regeneration. The key is the
  // storyboard itself, not `updated_at`: that is kept to the second, so two quick edits (moving a scene and then
  // adding one) would leave the list of problems from before the second edit on the screen.
  const storyboardKey = project?.storyboard ?? null;
  useEffect(() => {
    if (!storyboardKey) {
      setCheck(null);
      return;
    }
    let active = true;
    api
      .storyboardCheck(id)
      .then((result) => active && setCheck(result))
      .catch(() => active && setCheck(null));
    return () => {
      active = false;
    };
  }, [id, storyboardKey]);

  // A page that was reloaded while the model works finds the running analysis again.
  useEffect(() => {
    let active = true;
    api
      .activeJobs(id, "analyze_story")
      .then((jobs) => active && jobs.length > 0 && setJob(jobs[0]))
      .catch(() => undefined);
    api
      .storyStats(id)
      .then((data) => active && setStats(data))
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [id]);

  // Poll the running job every two seconds. The key is the job id, so a new progress reading does not restart this.
  useEffect(() => {
    if (!followedId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    const tick = async () => {
      try {
        const latest = await api.getJob(followedId);
        if (!active) return;
        failures = 0;
        setJob(latest);
        if (JOB_FINISHED.includes(latest.status)) return;
      } catch {
        if (!active) return;
        failures += 1;
        if (failures >= 5) {
          setJob(null);
          setActionError(
            "Lost contact with the API. The analysis may still be running on the server: reload this page to pick it up again.",
          );
          return;
        }
      }
      timer = setTimeout(tick, 2000);
    };
    timer = setTimeout(tick, 1000);
    return () => {
      active = false;
      if (timer) clearTimeout(timer);
    };
  }, [followedId]);

  // What happens when the analysis ends.
  useEffect(() => {
    if (!job || !finishedKey) return;
    setCancelling(false);
    if (job.status === "succeeded") {
      setWarnings(job.warnings);
      api
        .getProject(id)
        .then(setProject)
        .catch((err: Error) => setActionError(err.message));
    } else if (job.status === "failed") {
      setActionError(job.error ?? "The storyboard could not be generated.");
    }
    // Only the end of a job matters here, not every later change of the job object.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finishedKey]);

  async function generateStoryboard() {
    if (
      project?.storyboard &&
      !window.confirm("Regenerating replaces the current storyboard, including your edits and its approval. Continue?")
    ) {
      return;
    }
    setActionError(null);
    setWarnings([]);
    try {
      const started = await api.analyzeStory(id);
      setJob(started.job);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "The storyboard could not be generated.");
    }
  }

  async function stopAnalysis() {
    if (!job) return;
    setCancelling(true);
    try {
      setJob(await api.cancelJob(job.id));
    } catch (err) {
      setCancelling(false);
      setActionError(err instanceof Error ? err.message : "The analysis could not be stopped.");
    }
  }

  // The editors show a failed save themselves, so these let the error propagate.
  async function saveScene(scene: Scene) {
    setProject(await api.updateScene(id, scene));
    setWarnings([]);
  }

  // Scene structure (Phase 14). A failed change is shown by the storyboard itself, so these let the error propagate.
  async function addScene(narration: string, title: string, after: string) {
    setProject(await api.addScene(id, { narration, title: title || undefined, after }));
    setWarnings([]);
  }

  async function deleteScene(sceneId: string) {
    setProject(await api.deleteScene(id, sceneId));
    setWarnings([]);
  }

  async function moveScene(sceneId: string, direction: "up" | "down") {
    setProject(await api.moveScene(id, sceneId, direction));
    setWarnings([]);
  }

  async function saveCharacter(character: Character) {
    setProject(await api.updateCharacter(id, character));
    setWarnings([]);
  }

  async function approveStoryboard(acceptProblems = false) {
    if (acceptProblems) {
      const reasons = (check?.problems ?? []).map((problem) => `- ${problem}`).join("\n");
      const sure = window.confirm(
        `Approve with ${check?.problems.length ?? 0} problem(s) still in the storyboard?\n\n${reasons}\n\nThe voice and the video will be made from it as it is.`,
      );
      if (!sure) return;
    }
    setActionError(null);
    setApproving(true);
    try {
      setProject(await api.approveStoryboard(id, acceptProblems));
    } catch (err) {
      // The API says why it refused; show its reasons too.
      const reasons = (err instanceof ApiError ? (err.detail as { problems?: unknown } | null)?.problems : null) ?? null;
      if (Array.isArray(reasons)) setCheck({ ok: false, problems: reasons.map(String) });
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

  const steps = projectSteps({ project, problemCount: check ? check.problems.length : null, analyzing });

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

        <ProjectSteps steps={steps} />

        {analyzing && job ? <JobProgress job={job} onCancel={stopAnalysis} cancelling={cancelling} /> : null}
        {job?.status === "cancelled" ? (
          <p role="status" className="border border-neutral-300 px-4 py-3 text-sm text-neutral-700">
            {job.message || "Stopped."}
          </p>
        ) : null}
        {actionError ? (
          <p role="alert" className="border border-black px-4 py-3 text-sm">
            {actionError}
          </p>
        ) : null}
        {/* Once the approval check lists the problems (below, next to the Approve button) this box would say the same twice. */}
        {warnings.length > 0 && !(check && !check.ok) ? (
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

      <section id="step-story" className="scroll-mt-4 space-y-4">
        <h2 className="text-2xl font-semibold">Story</h2>
        <p className="max-w-prose whitespace-pre-wrap font-serif leading-relaxed text-neutral-900">
          {project.story_text}
        </p>
        {stats ? (
          <p className="max-w-prose text-sm leading-relaxed text-neutral-500">
            {stats.paragraphs} paragraphs, about {formatSeconds(stats.estimated_seconds)} read aloud (a rough
            estimate; the voice decides the real length).
            {stats.title ? ` The first heading, "${stats.title}", is used as the title and is not narrated.` : ""}
            {stats.mode === "script"
              ? ` Script mode: ${stats.speakers.length} speaker${stats.speakers.length === 1 ? "" : "s"} found (${stats.speakers.join(", ")}). Lines without a name are the narrator's.`
              : ""}
            {stats.beats > 0
              ? ` At a natural pace this is about ${formatSeconds(stats.natural_seconds)}; the storyboard will have at least ${stats.min_scenes} scenes.${
                  project.target_duration_seconds && stats.natural_seconds > project.target_duration_seconds * 1.1
                    ? ` That is longer than the ${formatSeconds(project.target_duration_seconds)} you aimed for: the story is kept in full, so shorten the text if you want it shorter.`
                    : ""
                }`
              : ""}
            {stats.direction_problems.length > 0 ? ` ${stats.direction_problems.join(" ")}` : ""}
            {stats.removed.filter((item) => item !== "title line" && item !== "title lines").length > 0
              ? ` Formatting marks that are ignored: ${stats.removed
                  .filter((item) => item !== "title line" && item !== "title lines")
                  .join(", ")}.`
              : ""}
          </p>
        ) : null}
      </section>

      {project.storyboard ? (
        <section id="step-storyboard" className="scroll-mt-4 space-y-8">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between sm:gap-6">
            <h2 className="text-2xl font-semibold">Storyboard</h2>
            {project.status === "approved" ? (
              <p className="text-sm text-neutral-600">Approved. Any edit withdraws the approval.</p>
            ) : (
              <div className="flex flex-wrap gap-3">
                {/* The API checks again on approval, so a check that could not be read never lets a bad storyboard through. */}
                <Button
                  onClick={() => approveStoryboard(false)}
                  disabled={approving || analyzing || (check !== null && !check.ok)}
                >
                  {approving ? "Approving" : "Approve storyboard"}
                </Button>
                {check && !check.ok ? (
                  <Button variant="secondary" onClick={() => approveStoryboard(true)} disabled={approving || analyzing}>
                    Approve anyway
                  </Button>
                ) : null}
              </div>
            )}
          </div>
          {project.status !== "approved" && check && !check.ok ? (
            <div role="status" className="space-y-2 border border-black px-4 py-3 text-sm">
              <p className="font-medium">
                {check.problems.length === 1 ? "1 problem stops" : `${check.problems.length} problems stop`} this
                storyboard from being approved. Fix {check.problems.length === 1 ? "it" : "them"} in the editor below,
                or approve anyway.
              </p>
              <ul className="list-disc space-y-1 pl-5 text-neutral-700">
                {check.problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            </div>
          ) : null}
          <StoryboardView
            story={project.storyboard}
            ratio={project.aspect_ratio}
            onSaveScene={saveScene}
            onSaveCharacter={saveCharacter}
            onAddScene={addScene}
            onDeleteScene={deleteScene}
            onMoveScene={moveScene}
          />
        </section>
      ) : null}

      {project.storyboard ? (
        <section id="step-voice" className="scroll-mt-4 space-y-8">
          <h2 className="text-2xl font-semibold">Voice</h2>
          <VoiceStudio project={project} onProjectChange={setProject} />
        </section>
      ) : null}

      {project.storyboard ? (
        <section id="step-visuals" className="scroll-mt-4 space-y-8">
          <h2 className="text-2xl font-semibold">Visuals</h2>
          <VisualStudio project={project} />
        </section>
      ) : null}

      {project.storyboard ? (
        <section id="step-video" className="scroll-mt-4 space-y-8">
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
