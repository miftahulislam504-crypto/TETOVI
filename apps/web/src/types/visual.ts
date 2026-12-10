// Mirrors apps/api/app/schemas/visual.py. Keep the two in sync.
import type { Job } from "./project";

export type VisualStatus = "pending" | "ready" | "stale" | "failed";
export type AssetKind = "background" | "character";

export interface LibraryOption {
  id: string;
  label: string;
}

export interface VisualCatalog {
  backgrounds: LibraryOption[];
  props: LibraryOption[];
  expressions: string[];
  poses: string[];
  facings: string[];
  weather: string[];
}

export interface CharacterLook {
  id: string;
  name: string;
  profile: {
    age_class: string;
    skin: string;
    hair_color: string;
    hair_style: string;
    beard: boolean;
    glasses: boolean;
    hat: string | null;
    outfit: string;
    top_color: string;
    bottom_color: string;
  };
}

export interface VisualAsset {
  id: string;
  kind: AssetKind;
  filename: string;
  mime: string;
  bytes: number;
  version: string;
}

export interface SceneCharacterLook {
  id: string;
  name: string;
  expression: string;
  pose: string;
  facing: string;
  asset_id: string | null;
}

export interface TransitionPlan {
  type: string;
  seconds: number;
}

/** What the user may choose for one scene. A missing field is chosen automatically. */
export interface VisualChoices {
  background?: string; // a library id, or "custom:<asset id>"
  props?: string[];
  weather?: string;
  order?: string[];
  characters?: Record<string, { expression?: string; pose?: string; facing?: string; asset?: string }>;
}

/** How sure the resolver is about one picture: ok (green), review (yellow), unresolved (red). */
export type CoverageStatus = "ok" | "review" | "unresolved";

export interface CoverageAlternative {
  id: string; // a background id: choosing it sets the scene's background
  label: string;
  confidence: number;
}

/** One picture decision of a scene: what the story asked for, what is drawn, how sure we are. */
export interface CoverageItem {
  kind: "location" | "prop" | "pose" | "expression" | "metaphor";
  wanted: string;
  id: string | null; // what is drawn; null when there is no picture
  label: string;
  confidence: number;
  status: CoverageStatus;
  source: string; // hint | model | inherited | override | upload | implied | legacy | scene
  reason: string;
  alternatives: CoverageAlternative[];
  character_id?: string | null;
}

export interface SceneCoverage {
  status: CoverageStatus; // the worst of its items
  green: number;
  yellow: number;
  red: number;
  v2: boolean; // false: the scene has no director tags, so every item is a keyword guess
  items: CoverageItem[];
}

export interface KitCount {
  exact: number;
  close: number;
  none: number;
  total: number;
}

export interface Coverage {
  scenes: number;
  green: number; // scenes whose pictures are all sure
  yellow: number;
  red: number; // scenes with something that has no picture
  kit: Record<"locations" | "props" | "poses" | "expressions" | "metaphors", KitCount>;
}

export interface SceneVisual {
  scene_id: string;
  title: string;
  status: VisualStatus;
  error: string | null;
  version: string;
  template: string;
  background: { id: string; source: "auto" | "override" | "custom"; asset_id: string | null; label: string };
  props: LibraryOption[];
  weather: string;
  characters: SceneCharacterLook[];
  camera: string;
  duration_seconds: number;
  transition_in: TransitionPlan;
  transition_out: TransitionPlan;
  overrides: VisualChoices;
  warnings: string[];
  has_png: boolean;
  coverage: SceneCoverage | null;
}

export interface VisualState {
  ready: boolean;
  png_available: boolean;
  catalog: VisualCatalog;
  characters: CharacterLook[];
  assets: VisualAsset[];
  scenes: SceneVisual[];
  coverage: Coverage | null;
}

export interface GenerateVisualResponse {
  state: VisualState;
  job: Job;
  attempted: number;
  generated: number;
  failures: { scene_id: string; error: string }[];
}
