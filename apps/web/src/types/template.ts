// Mirrors apps/api/app/schemas/template.py. Keep the two in sync.
import type { Project } from "./project";
import type { RenderSettings } from "./render";
import type { AspectRatio, Language } from "./story";
import type { EmotionModel } from "./voice";

export interface ProjectTemplate {
  id: string;
  name: string;
  description: string;
  /** Built-in templates are fixed. The others were saved from a project. */
  builtin: boolean;
  created_at: string | null;
  /** null: chosen when the template is used. */
  language: Language | null;
  aspect_ratio: AspectRatio;
  target_duration_seconds: number | null;
  voice_id: string | null;
  render_settings: RenderSettings;
  emotion_model: EmotionModel;
}

export interface UseTemplateInput {
  title: string;
  story_text: string;
  language?: Language | null;
}

export interface ProjectFromTemplate {
  project: Project;
  /** Anything in the template that could not be applied. */
  notes: string[];
}
