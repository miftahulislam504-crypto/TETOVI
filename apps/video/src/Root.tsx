import { Composition } from "remotion";
import { Spike, spikeDuration } from "./spike/Spike";
import rawTimeline from "./spike/timeline.json";
import type { SpikeProps, Timeline } from "./spike/types";

const timeline = rawTimeline as Timeline;

export const RemotionRoot = () => (
  <Composition
    id="Spike"
    component={Spike}
    width={timeline.width}
    height={timeline.height}
    fps={timeline.fps}
    durationInFrames={spikeDuration(10)}
    defaultProps={{ seconds: 10 } satisfies SpikeProps}
    // `--props='{"seconds":60}'` makes the 60-second video that the speed test uses.
    calculateMetadata={({ props }) => ({ durationInFrames: spikeDuration(props.seconds) })}
  />
);
