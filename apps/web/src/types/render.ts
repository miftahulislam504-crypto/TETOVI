// Mirrors apps/api/app/schemas/render.py and the timeline built by apps/api/app/timeline_engine/timeline.py.
// Keep the three in sync.

export type SubtitleMode = "off" | "burned" | "soft" | "both";
export type MusicMode = "off" | "generated" | "file";
/** full: moving limbs, blinking and a mouth that follows the voice. basic: the characters only breathe. */
export type CharacterMotion = "full" | "basic";
export type QualityId = "preview" | "standard" | "final";
export type RenderStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled";
/** Where a render runs: on this computer, or on a GitHub Actions runner. */
export type Executor = "local" | "github";

export interface RenderSettings {
  subtitles: SubtitleMode;
  music: MusicMode;
  music_file: string | null;
  music_volume: number;
  ambience: boolean;
  ambience_volume: number;
  character_motion: CharacterMotion;
}

/** Only the fields sent are changed. */
export type RenderSettingsPatch = Partial<RenderSettings>;

export interface RenderCheck {
  key: string;
  ok: boolean;
  message: string;
}

export interface QualityInfo {
  id: QualityId;
  label: string;
  fps: number;
  width: number;
  height: number;
}

export interface RenderFile {
  name: string;
  kind: string;
  bytes: number;
  media_type: string;
}

export interface RenderVideo {
  width: number;
  height: number;
  fps: number;
  duration_seconds: number;
  subtitles: SubtitleMode;
  bytes: number;
}

export interface RenderJob {
  id: string;
  project_id: string;
  status: RenderStatus;
  /** check, frames, transitions, audio, encode, finish while running; the status afterwards.
   *  A GitHub render also passes package, upload, github-queued, github-setup, github-render,
   *  github-upload and collect. */
  stage: string;
  /** 0 to 1 */
  progress: number;
  quality: QualityId;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  executor: Executor;
  cancel_requested: boolean;
  render_hash: string;
  files: RenderFile[];
  video: RenderVideo | null;
  /** The run's page on GitHub, once the workflow has started. */
  github_run_url: string | null;
}

export interface GitHubSummary {
  configured: boolean;
  repo: string | null;
  workflow: string;
  ref: string;
  /** Environment variables still to set, by name. */
  missing: string[];
  /** True when the runner can report progress back to this API. */
  callbacks: boolean;
  /** A render on GitHub could start now. */
  ready: boolean;
}

export interface GitHubCheck {
  ok: boolean;
  checks: RenderCheck[];
}

export interface TimelineTransition {
  type: string;
  seconds: number;
}

export interface TimelineScene {
  id: string;
  index: number;
  title: string;
  emotion: string;
  start: number;
  end: number;
  duration: number;
  narration_end: number;
  visual_start: number;
  visual_end: number;
  transition_in: TimelineTransition;
  transition_out: TimelineTransition;
  spoken: boolean;
}

export interface TimelineVoiceItem {
  id: string;
  scene_id: string;
  kind: string;
  speaker_id: string;
  emotion: string;
  text: string;
  start: number;
  end: number;
}

export interface TimelineCue {
  index: number;
  start: number;
  end: number;
  text: string;
}

export interface TimelineMusicClip {
  start: number;
  end: number;
  source: "generated" | "file";
  mood?: string;
  file?: string;
}

export interface TimelineSoundClip {
  start: number;
  end: number;
  sound: string;
}

export interface Timeline {
  version: number;
  duration_seconds: number;
  narration_seconds: number;
  scenes: TimelineScene[];
  tracks: {
    voice: TimelineVoiceItem[];
    subtitles: TimelineCue[];
    music: TimelineMusicClip[];
    sfx: TimelineSoundClip[];
  };
}

export interface RenderOverview {
  ready: boolean;
  checks: RenderCheck[];
  warnings: string[];
  github: GitHubSummary;
  settings: RenderSettings;
  music_files: string[];
  ambience_labels: Record<string, string>;
  qualities: QualityInfo[];
  default_quality: QualityId;
  timeline: Timeline | null;
  render_hash: string | null;
  active_job: RenderJob | null;
  latest_render: RenderJob | null;
  /** True when rendering now would give the same video as the latest render. */
  latest_is_current: boolean;
  jobs: RenderJob[];
}
