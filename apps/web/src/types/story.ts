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
export const TRANSITIONS = ["cut", "fade", "dissolve", "slide", "whip", "zoom", "flash"] as const;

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
  /** Kept from the Story Card so a voice can be suggested; "unknown" means the story does not say. */
  gender: Gender;
  age_group: AgeGroup;
}

export type Gender = "male" | "female" | "unknown";
export type AgeGroup = "child" | "teen" | "adult" | "elder" | "unknown";

export interface DialogueLine {
  character_id: string;
  text: string;
  emotion: Emotion;
}

export interface DirectedCharacter {
  id: string;
  pose: string;
  expression: string;
}

/** The director's tags (story engine v2). Every id comes from the closed vocabulary; "unknown" is never a quiet default. */
export interface SceneDirection {
  location: string;
  weather: string;
  props: string[];
  characters: DirectedCharacter[];
  shot: string;
  metaphor: string | null;
  sfx: string[];
  music_mood: string;
  note: string;
  flags: string[];
  /** Where each tag came from: hint (the writer said it), model, inherited. */
  sources: Record<string, string>;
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
  /** Present on storyboards made by story engine v2; older ones have none. */
  direction?: SceneDirection | null;
}

export interface Story {
  title: string;
  language: Language;
  summary: string;
  characters: Character[];
  scenes: Scene[];
}
