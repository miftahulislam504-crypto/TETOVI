// Mirrors apps/api/app/schemas/codespace.py.

export interface CodespaceBusy {
  local_renders: number;
  github_renders: number;
  batch_items: number;
}

export interface CodespaceStatus {
  /** False when the API is not running inside a Codespace; the stop button is then hidden. */
  available: boolean;
  name: string | null;
  /** A token that may stop the Codespace is set. */
  can_stop: boolean;
  /** Settings still to be filled in, by environment variable name. */
  missing: string[];
  busy: CodespaceBusy;
  /** Where a stopped Codespace is started again. */
  url: string;
}

export interface CodespaceStop {
  stopping: boolean;
  name: string;
  url: string;
}
