import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { GROUND_Y } from "./Backgrounds";

interface Props {
  /** Frames since the whole video started, so speech and blinking line up with the narration. */
  globalFrame: number;
  speaking: boolean;
  /** A different mood per scene, to check that a face can change. */
  mood: "calm" | "worried";
}

/** One character as a group of SVG shapes: it walks in, sways, blinks, moves its arms and, while speaking, its mouth. */
export const Character: React.FC<Props> = ({ globalFrame, speaking, mood }) => {
  const sceneFrame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const enter = spring({ frame: sceneFrame, fps, config: { damping: 200 } });
  const x = 540 + interpolate(enter, [0, 1], [-700, 0]);
  const sway = Math.sin(globalFrame / 14) * 5;
  const lean = Math.sin(globalFrame / 22) * 1.2;
  // Blink for four frames every 90.
  const blink = globalFrame % 90 < 4 ? 0.1 : 1;
  const mouthOpen = speaking ? 6 + 24 * Math.abs(Math.sin(globalFrame * 0.85)) : 0;
  const armSwing = (speaking ? 22 : 6) * Math.sin(globalFrame / (speaking ? 7 : 16));
  const browTilt = mood === "worried" ? 14 : 0;

  return (
    <g transform={`translate(${x} ${GROUND_Y + 40 + sway}) rotate(${lean})`}>
      <ellipse cx={0} cy={0} rx={190} ry={34} fill="#000000" opacity={0.25} />
      <g transform="translate(0 -40)">
        <rect x={-70} y={-330} width={56} height={330} rx={26} fill="#2f3e6b" />
        <rect x={14} y={-330} width={56} height={330} rx={26} fill="#2f3e6b" />
        <rect x={-130} y={-760} width={260} height={470} rx={90} fill="#e0572f" />
        <g transform={`rotate(${armSwing} -120 -690)`}>
          <rect x={-190} y={-710} width={64} height={330} rx={30} fill="#e0572f" />
        </g>
        <g transform={`rotate(${-armSwing} 120 -690)`}>
          <rect x={126} y={-710} width={64} height={330} rx={30} fill="#e0572f" />
        </g>
        <rect x={-30} y={-810} width={60} height={70} fill="#d9a07a" />
        <circle cx={0} cy={-900} r={118} fill="#e8b490" />
        <path d="M -122 -910 Q -110 -1040 0 -1034 Q 110 -1040 122 -910 Q 70 -975 0 -970 Q -70 -975 -122 -910 Z" fill="#2a1d18" />
        <g transform={`scale(1 ${blink})`} style={{ transformOrigin: "0px -905px" }}>
          <ellipse cx={-42} cy={-905} rx={14} ry={18} fill="#1a1a1a" />
          <ellipse cx={42} cy={-905} rx={14} ry={18} fill="#1a1a1a" />
        </g>
        <line x1={-62} y1={-945 + browTilt / 2} x2={-24} y2={-950 - browTilt / 2} stroke="#2a1d18" strokeWidth={8} strokeLinecap="round" />
        <line x1={62} y1={-945 + browTilt / 2} x2={24} y2={-950 - browTilt / 2} stroke="#2a1d18" strokeWidth={8} strokeLinecap="round" />
        {mouthOpen > 0 ? (
          <ellipse cx={0} cy={-850} rx={26} ry={mouthOpen} fill="#7a2230" />
        ) : (
          <path d="M -26 -850 Q 0 -836 26 -850" stroke="#7a2230" strokeWidth={8} fill="none" strokeLinecap="round" />
        )}
      </g>
    </g>
  );
};
