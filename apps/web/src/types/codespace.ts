/** Whether the page may offer to stop the Codespace the API runs in, and what stopping would lose. */
export interface CodespaceStatus {
  /** False everywhere except inside a Codespace: the page shows nothing. */
  in_codespace: boolean;
  name: string | null;
  /** In a Codespace, and the token is set. */
  can_stop: boolean;
  /** Settings still to fill in, by environment variable name. */
  missing: string[];
  /** What to do about the missing settings; empty when nothing is missing. */
  message: string;
  /** What stopping now would lose, one sentence each. Empty when nothing is in the way. */
  busy: string[];
}

export interface CodespaceStopResult {
  stopping: boolean;
  name: string;
}
