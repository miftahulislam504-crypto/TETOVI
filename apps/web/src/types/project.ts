import type { AspectRatio, Language, Story } from "./story";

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

export interface Job {
  id: string;
  project_id: string;
  kind: string;
  status: string;
  attempts: number;
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface AnalyzeResponse {
  storyboard: Story;
  job: Job;
  warnings: string[];
}

export interface LlmHealth {
  status: string;
  ollama: {
    reachable: boolean;
    model: string;
    model_available: boolean;
    detail: string;
  };
}
