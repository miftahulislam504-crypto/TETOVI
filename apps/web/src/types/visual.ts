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
}

export interface VisualState {
  ready: boolean;
  png_available: boolean;
  catalog: VisualCatalog;
  characters: CharacterLook[];
  assets: VisualAsset[];
  scenes: SceneVisual[];
}

export interface GenerateVisualResponse {
  state: VisualState;
  job: Job;
  attempted: number;
  generated: number;
  failures: { scene_id: string; error: string }[];
}
