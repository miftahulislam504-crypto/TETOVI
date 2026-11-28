// Mirrors apps/api/app/schemas/story.py. Keep the two in sync.
export type Language = "bn" | "en";
export type AspectRatio = "16:9" | "9:16" | "1:1";

export const EMOTIONS = [
  "neutral", "happy", "sad", "angry", "fearful",
  "surprised", "tense", "calm", "hopeful", "determined",
] as const;
export const TIMES_OF_DAY = ["dawn", "morning", "afternoon", "evening", "night", "unspecified"] as const;
export const CAMERA_MOVES = [
  "static", "pan_left", "pan_right", "zoom_in", "zoom_out", "tilt_up", "tilt_down",
] as const;
export const TRANSITIONS = ["cut", "fade", "dissolve", "slide"] as const;

export type Emotion = (typeof EMOTIONS)[number];
export type TimeOfDay = (typeof TIMES_OF_DAY)[number];
export type CameraMove = (typeof CAMERA_MOVES)[number];
export type Transition = (typeof TRANSITIONS)[number];

export interface Character {
  id: string;
  name: string;
  role: string;
  age_description: string;
  appearance: string;
  hair: string;
  clothing: string;
  colors: string[];
  distinctive_features: string;
}

export interface DialogueLine {
  character_id: string;
  text: string;
  emotion: Emotion;
}

export interface Scene {
  id: string;
  title: string;
  location: string;
  time_of_day: TimeOfDay;
  mood: string;
  emotion: Emotion;
  narration: string;
  dialogue: DialogueLine[];
  characters_present: string[];
  visual_description: string;
  camera: CameraMove;
  estimated_duration_seconds: number;
  transition: Transition;
}

export interface Story {
  title: string;
  language: Language;
  summary: string;
  characters: Character[];
  scenes: Scene[];
}
