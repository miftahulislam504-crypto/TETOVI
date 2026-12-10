// Mirrors apps/api/app/schemas/voice.py. Keep the two in sync.
import type { Job } from "./project";
import type { AgeGroup, Emotion, Gender, Language } from "./story";

export interface VoiceInfo {
  id: string;
  label: string;
  engine: string;
  language: Language;
  /** True only after the voice passed the benchmark in docs/voice-engine.md. */
  verified: boolean;
  license: string;
  available: boolean;
  detail: string;
  /** The voice acts the emotion itself, so its speed and pitch are not bent afterwards. */
  native_emotion: boolean;
  /** Letters per second at normal speed, when measured (the yardstick of the audio check). */
  chars_per_second: number | null;
  gender: "" | "female" | "male" | "neutral";
  age: "" | "child" | "young" | "adult" | "older";
  /** Where the tick comes from: the flag in models/voices.json, or a listening rating of 4 or more. */
  verified_by: "" | "config" | "listening test";
  rating: number | null;
  rating_note: string;
  /** The voice's model or settings changed after it was rated, so the rating no longer counts. */
  rating_outdated: boolean;
}

export interface VoiceTestLine {
  number: number;
  text: string;
  /** The sample for this line was made with the voice as it is now. */
  ready: boolean;
}

export interface VoiceTest {
  voice_id: string;
  label: string;
  lines: VoiceTestLine[];
  /** False for development placeholder tones. */
  can_verify: boolean;
  rating: number | null;
  note: string;
  rating_outdated: boolean;
  verified_score: number;
  verified: boolean;
}

export interface CastSuggestion {
  character_id: string;
  name: string;
  /** null: no voice could be matched, `reason` says why. */
  voice_id: string | null;
  reason: string;
  /** Who else has the same voice when voices ran out ("narrator" or a character id). */
  shared_with: string[];
}

export interface VoiceList {
  voices: VoiceInfo[];
  ffmpeg_available: boolean;
}

export interface Prosody {
  speed: number;
  pitch: number;
  gain_db: number;
  pause_before: number;
  pause_after: number;
  sentence_gap: number;
}

export interface SegmentOverrides {
  intensity?: number;
  speed?: number;
  pitch?: number;
  pause_before?: number;
  pause_after?: number;
}

export interface VoiceChunk {
  text: string;
  start: number;
  end: number;
}

export type SegmentStatus = "pending" | "ready" | "stale" | "failed";
export type SceneVoiceStatus = "pending" | "partial" | "stale" | "ready" | "failed";

export interface VoiceSegment {
  id: string;
  scene_id: string;
  position: number;
  kind: "narration" | "dialogue";
  speaker_id: string;
  text: string;
  emotion: Emotion;
  voice_id: string;
  status: SegmentStatus;
  error: string | null;
  duration_seconds: number | null;
  start_seconds: number | null;
  end_seconds: number | null;
  audio_version: string | null;
  prosody: Prosody;
  overrides: SegmentOverrides;
  chunks: VoiceChunk[];
  /** What the voice is given, when it differs from `text`: numbers in words, dictionary spellings. */
  spoken: string | null;
  qa: SegmentQa | null;
}

export type QaStatus = "ok" | "warn" | "fail";

export interface QaIssue {
  code: string;
  level: "warn" | "fail";
  message: string;
}

/** The audio check of one ready line (Phase 12.4). */
export interface SegmentQa {
  status: QaStatus;
  /** Where the expected pace came from: the voice's measured pace, this project's own lines, or a guess. */
  basis: "voice" | "learned" | "default";
  issues: QaIssue[];
  metrics: Record<string, number | null>;
  attempts?: number;
}

export interface SceneVoice {
  scene_id: string;
  title: string;
  status: SceneVoiceStatus;
  duration_seconds: number | null;
  segments: VoiceSegment[];
}

/** One character of the story and the voice that speaks their lines. */
export interface CastMember {
  character_id: string;
  name: string;
  /** Lines of dialogue this character speaks in the storyboard. */
  lines: number;
  /** The voice chosen for this character, or null to use the narrator's voice. */
  voice_id: string | null;
  /** The voice that really speaks: the choice, else the project's voice. */
  effective_voice_id: string | null;
  /** From the story (Phase 12.3). */
  gender: Gender;
  age_group: AgeGroup;
}

export interface VoiceState {
  /** The narrator's voice, and the default for every character. */
  voice_id: string | null;
  ready: boolean;
  total_duration_seconds: number | null;
  scenes: SceneVoice[];
  cast: CastMember[];
  /** How emotion is performed: each line on its own, or shaped by the lines around it. */
  emotion_model: EmotionModel;
  /** How English words inside Bengali text are spoken. */
  english_words: EnglishWords;
  /** Lines by audio-check result. */
  qa_summary: { ok: number; warn: number; fail: number; unchecked: number };
}

export type EnglishWords = "phonetic" | "as_is";

/** Written word or phrase -> how it is spelled so the voice says it right. */
export type PronunciationEntries = Record<string, string>;

export interface GenerateVoiceResponse {
  state: VoiceState;
  job: Job;
  attempted: number;
  generated: number;
  failures: { segment_id: string; error: string }[];
}

export type EmotionModel = "basic" | "contextual";

/** Credits on the metered voice service (ElevenLabs): this machine's own count for the current period. */
export interface Credits {
  provider: string;
  /** An API key is set. */
  configured: boolean;
  /** This machine keeps a count. */
  tracked: boolean;
  limit: number;
  used: number | null;
  remaining: number | null;
  period_start: string | null;
}

export interface VoiceCredits extends Credits {
  /** Lines that would be sent to a metered voice. */
  pending_segments: number;
  /** At most what they cost; lines already made, or cached, cost nothing. */
  pending_credits: number;
  by_voice: Record<string, number>;
  enough: boolean;
}
