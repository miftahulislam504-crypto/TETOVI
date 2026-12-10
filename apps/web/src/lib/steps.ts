import type { Project } from "@/types/project";

/** The five stages of a project, in order. The page has one section for each (the ids below). */
export type StepKey = "story" | "storyboard" | "voice" | "visuals" | "video";

/**
 * done       finished
 * ready      can be done now and nothing is in the way
 * attention  needs the person: something is wrong or waiting for their decision
 * working    a background job is running
 * todo       the next thing to do
 * locked     cannot be started yet; `reason` says what to do first
 */
export type StepState = "done" | "ready" | "attention" | "working" | "todo" | "locked";

export interface Step {
  key: StepKey;
  label: string;
  /** The id of the section on the page, for the link. */
  anchor: string;
  state: StepState;
  /** One plain line: why a step is locked or needs attention, or what comes next. */
  reason: string;
}

interface Inputs {
  project: Pick<Project, "status" | "storyboard">;
  /** What stops the storyboard from being approved. Null while it has not been read. */
  problemCount: number | null;
  /** The story is being analyzed in the background. */
  analyzing: boolean;
}

/**
 * Where a project stands, step by step. Voice and Video need an approved storyboard (the API refuses them
 * otherwise); Visuals only need a storyboard, so they stay open while it is being checked.
 */
export function projectSteps({ project, problemCount, analyzing }: Inputs): Step[] {
  const hasBoard = project.storyboard !== null && project.storyboard !== undefined;
  const approved = project.status === "approved";

  const storyboard: Pick<Step, "state" | "reason"> = analyzing
    ? { state: "working", reason: "The story is being turned into scenes." }
    : !hasBoard
      ? { state: "todo", reason: "Analyze the story to make a storyboard." }
      : approved
        ? { state: "done", reason: "Approved." }
        : problemCount !== null && problemCount > 0
          ? {
              state: "attention",
              reason: `${problemCount} problem${problemCount === 1 ? "" : "s"} stop${problemCount === 1 ? "s" : ""} the approval: fix ${problemCount === 1 ? "it" : "them"} or approve anyway.`,
            }
          : { state: "ready", reason: "Check the scenes, then approve the storyboard." };

  const needsApproval = (label: string): Pick<Step, "state" | "reason"> =>
    !hasBoard
      ? { state: "locked", reason: "Make a storyboard first." }
      : !approved
        ? { state: "locked", reason: `Approve the storyboard to open ${label}.` }
        : { state: "ready", reason: "" };

  return [
    { key: "story", label: "Story", anchor: "step-story", state: "done", reason: "" },
    { key: "storyboard", label: "Storyboard", anchor: "step-storyboard", ...storyboard },
    { key: "voice", label: "Voice", anchor: "step-voice", ...needsApproval("the voice") },
    {
      key: "visuals",
      label: "Visuals",
      anchor: "step-visuals",
      ...(hasBoard ? { state: "ready" as StepState, reason: "" } : { state: "locked" as StepState, reason: "Make a storyboard first." }),
    },
    { key: "video", label: "Video", anchor: "step-video", ...needsApproval("the video") },
  ];
}

/** The first step that is not done and not locked: where the person should go next. */
export function nextStep(steps: Step[]): Step | null {
  return steps.find((step) => step.state !== "done" && step.state !== "locked") ?? null;
}
