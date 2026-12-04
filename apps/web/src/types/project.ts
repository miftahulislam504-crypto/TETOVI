import type { AspectRatio, Language, Story } from "./story";
import type { ModelHint } from "./system";

export interface ProjectSummary {
  id: string;
  title: string;
  language: Language;
  aspect_ratio: AspectRatio;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface Project extends ProjectSummary {
  story_text: string;
  target_duration_seconds: number | null;
  voice_id: string | null;
  storyboard: Story | null;
}

export interface ProjectInput {
  title: string;
  story_text: string;
  language: Language;
  aspect_ratio: AspectRatio;
  target_duration_seconds: number | null;
  voice_id?: string | null;
}

export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";

export interface Job {
  id: string;
  project_id: string;
  kind: string;
  status: JobStatus;
  attempts: number;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  /** Where a background job is: reading, cleaning, asking_model, checking, saving. */
  stage: string;
  /** 0 to 1. */
  progress: number;
  message: string;
  cancel_requested: boolean;
  /** Problems the model did not fix; the person corrects them in the editor. */
  warnings: string[];
}

export const JOB_FINISHED: JobStatus[] = ["succeeded", "failed", "cancelled"];

/** Starting an analysis returns at once; the work runs in the background. */
export interface AnalyzeStart {
  job_id: string;
  job: Job;
}

/** Whether the storyboard may be approved, and if not, why. */
export interface StoryboardCheck {
  ok: boolean;
  problems: string[];
}

export interface StoryStats {
  paragraphs: number;
  characters: number;
  /** A rough length read aloud, in seconds. An estimate; the voice decides the real length. */
  estimated_seconds: number;
  title: string | null;
  removed: string[];
  /** What the story engine reads from the text before any model is asked (Phase 10). */
  mode: "script" | "prose";
  speakers: string[];
  beats: number;
  /** At a natural pace: the length the storyboard will have. */
  natural_seconds: number;
  /** The fewest scenes the approve gate accepts. */
  min_scenes: number;
  /** [..] directions in the story that are not understood. */
  direction_problems: string[];
}

export interface LlmHealth {
  status: string;
  ollama: {
    reachable: boolean;
    model: string;
    model_available: boolean;
    detail: string;
  };
  model_hint: ModelHint;
  /** Which model answers: "ollama" (this computer) or "groq" (a hosted one that receives the story text). */
  provider?: string;
  cloud?: boolean;
}
