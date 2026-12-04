import { loadFont } from "@remotion/fonts";
import { fade } from "@remotion/transitions/fade";
import { slide } from "@remotion/transitions/slide";
import { linearTiming, TransitionSeries } from "@remotion/transitions";
import React from "react";
import { AbsoluteFill, Audio, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { Day, Night } from "./Backgrounds";
import { Character } from "./Character";
import rawTimeline from "./timeline.json";
import type { SpikeProps, Timeline } from "./types";

const timeline = rawTimeline as Timeline;

// The bundled Bengali font, the same file the subtitles use today. It is copied to public/fonts by `npm run prepare-assets`.
loadFont({ family: "Hind Siliguri", url: staticFile("fonts/HindSiliguri-Regular.ttf"), weight: "400" });

const TRANSITION_FRAMES = 15;
const SCENE_FRAMES = Math.round(timeline.sceneSeconds * timeline.fps);

const sceneCount = (seconds: number) => Math.max(1, Math.round(seconds / timeline.sceneSeconds));

/** Scenes overlap by one transition, so n scenes last n * 5 s plus one transition. */
export const spikeDuration = (seconds: number) => sceneCount(seconds) * SCENE_FRAMES + TRANSITION_FRAMES;

const speechAt = (seconds: number) => {
  const within = seconds % timeline.sceneSeconds;
  return timeline.speech.some((s) => within >= s.from && within < s.to);
};

/** The music is quiet while the narrator speaks and rises between lines, in a 0.3 s ramp. */
const musicVolume = (frame: number, fps: number) => {
  const t = frame / fps;
  const within = t % timeline.sceneSeconds;
  const ramp = 0.3;
  const distances = timeline.speech.map((s) => (within < s.from ? s.from - within : within > s.to ? within - s.to : 0));
  const outside = Math.min(1, Math.min(...distances) / ramp);
  return 0.12 + (0.4 - 0.12) * outside;
};

const SceneView: React.FC<{ index: number }> = ({ index }) => {
  const local = useCurrentFrame();
  const { fps } = useVideoConfig();
  const globalFrame = index * SCENE_FRAMES + local;
  const speaking = speechAt(globalFrame / fps);
  // A slow push-in over the scene: the camera is never still.
  const zoom = 1 + local * 0.00022;
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ transform: `scale(${zoom})`, transformOrigin: "50% 70%" }}>
        {index % 2 === 0 ? <Day /> : <Night />}
        <svg width={timeline.width} height={timeline.height} viewBox={`0 0 ${timeline.width} ${timeline.height}`} style={{ position: "absolute", inset: 0 }}>
          <Character globalFrame={globalFrame} speaking={speaking} mood={index % 2 === 0 ? "calm" : "worried"} />
        </svg>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/** Captions sit above the scenes so that a transition does not move them. */
const Captions: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const seconds = frame / fps;
  const within = seconds % timeline.sceneSeconds;
  const line = timeline.captions.find((c) => within >= c.from && within < c.to);
  if (!line) return null;
  return (
    <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "center" }}>
      <div
        style={{
          marginBottom: 288,
          width: timeline.width - 108,
          textAlign: "center",
          fontFamily: "'Hind Siliguri', sans-serif",
          fontSize: 60,
          lineHeight: 1.35,
          color: "#ffffff",
          WebkitTextStroke: "7px #000000",
          paintOrder: "stroke fill",
        }}
      >
        {line.text}
      </div>
    </AbsoluteFill>
  );
};

export const Spike: React.FC<SpikeProps> = ({ seconds }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const count = sceneCount(seconds);
  const flashFrame = Math.round(timeline.flashAtSeconds * fps);
  const items: React.ReactNode[] = [];
  for (let i = 0; i < count; i += 1) {
    if (i > 0) {
      items.push(
        <TransitionSeries.Transition
          key={`t${i}`}
          presentation={i % 2 === 0 ? slide({ direction: "from-right" }) : fade()}
          timing={linearTiming({ durationInFrames: TRANSITION_FRAMES })}
        />,
      );
    }
    items.push(
      <TransitionSeries.Sequence key={`s${i}`} durationInFrames={SCENE_FRAMES + TRANSITION_FRAMES}>
        <SceneView index={i} />
      </TransitionSeries.Sequence>,
    );
  }

  return (
    <AbsoluteFill style={{ backgroundColor: "#000000" }}>
      <TransitionSeries>{items}</TransitionSeries>
      <Captions />
      {frame >= flashFrame && frame < flashFrame + 3 ? <AbsoluteFill style={{ backgroundColor: "#ffffff" }} /> : null}
      <Audio src={staticFile("spike/narration.wav")} />
      <Audio src={staticFile("spike/music.wav")} volume={(f) => musicVolume(f, fps)} />
    </AbsoluteFill>
  );
};
