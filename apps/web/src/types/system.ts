export type CheckStatus = "ok" | "warn" | "fail";

export interface SystemCheckItem {
  id: string;
  label: string;
  status: CheckStatus;
  /** What was found. */
  detail: string;
  /** What to do about it; empty when status is ok. */
  fix: string;
}

export interface SystemCheckReport {
  /** False when something that must work does not. */
  ok: boolean;
  failed: number;
  warnings: number;
  checks: SystemCheckItem[];
}

/** What a model of the running size can be trusted with: a guess from its name, not a measurement. */
export interface ModelHint {
  model: string;
  size_billions: number | null;
  level: "tags_only" | "bengali_unverified" | "unknown" | "cloud";
  summary: string;
}
