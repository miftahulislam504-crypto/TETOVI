export interface Timeline {
  fps: number;
  width: number;
  height: number;
  /** How long each scene lasts, in seconds. */
  sceneSeconds: number;
  /** When the narrator speaks, in seconds from the start of each scene. */
  speech: { from: number; to: number }[];
  captions: { from: number; to: number; text: string }[];
  /** The picture flashes white here and the narration has a beep at the same moment, so the sync can be measured. */
  flashAtSeconds: number;
}

// A type alias, not an interface: Remotion needs props that fit a plain record.
export type SpikeProps = {
  /** Total length of the test video. 10 tests the features, 60 tests the speed. */
  seconds: number;
};
