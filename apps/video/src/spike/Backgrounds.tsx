import React from "react";

/** The scene backgrounds are plain SVG, drawn the way Phase 4 draws them: sky, far shapes, middle, ground. */

const W = 1080;
const H = 1920;
const GROUND_Y = 1240;

const STARS = Array.from({ length: 46 }, (_, i) => ({
  x: (i * 197) % W,
  y: (i * 131) % 700,
  r: 2 + (i % 3),
}));

const WINDOWS = Array.from({ length: 24 }, (_, i) => ({
  x: 90 + (i % 6) * 150,
  y: 880 + Math.floor(i / 6) * 80,
  lit: (i * 7) % 3 !== 0,
}));

export const Day: React.FC = () => (
  <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
    <defs>
      <linearGradient id="daySky" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#7fb8ff" />
        <stop offset="0.7" stopColor="#fde2b3" />
      </linearGradient>
      <radialGradient id="sunHalo">
        <stop offset="0" stopColor="#fff3c4" stopOpacity="0.9" />
        <stop offset="1" stopColor="#fff3c4" stopOpacity="0" />
      </radialGradient>
    </defs>
    <rect width={W} height={GROUND_Y} fill="url(#daySky)" />
    <circle cx={780} cy={520} r={340} fill="url(#sunHalo)" />
    <circle cx={780} cy={520} r={150} fill="#ffd36b" />
    <path d={`M0 ${GROUND_Y - 280} Q 260 ${GROUND_Y - 520} 540 ${GROUND_Y - 300} T ${W} ${GROUND_Y - 330} V ${GROUND_Y} H0 Z`} fill="#9fcf9a" />
    <rect x={620} y={GROUND_Y - 360} width={300} height={260} fill="#e8c9a0" />
    <polygon points={`590,${GROUND_Y - 360} 770,${GROUND_Y - 500} 950,${GROUND_Y - 360}`} fill="#c0674b" />
    <rect x={700} y={GROUND_Y - 230} width={80} height={130} fill="#8b5a3c" />
    <rect x={0} y={GROUND_Y} width={W} height={H - GROUND_Y} fill="#6fae6a" />
    <rect x={0} y={GROUND_Y} width={W} height={14} fill="#5a9856" />
  </svg>
);

export const Night: React.FC = () => (
  <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}>
    <defs>
      <linearGradient id="nightSky" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#090d2b" />
        <stop offset="1" stopColor="#4a3a78" />
      </linearGradient>
    </defs>
    <rect width={W} height={GROUND_Y} fill="url(#nightSky)" />
    {STARS.map((s, i) => (
      <circle key={i} cx={s.x} cy={s.y} r={s.r} fill="#ffffff" opacity={0.8} />
    ))}
    <circle cx={800} cy={420} r={110} fill="#f4f1de" />
    <circle cx={845} cy={395} r={96} fill="#090d2b" opacity={0} />
    <rect x={40} y={GROUND_Y - 420} width={420} height={420} fill="#1b1f45" />
    <rect x={520} y={GROUND_Y - 620} width={300} height={620} fill="#222657" />
    <rect x={860} y={GROUND_Y - 340} width={200} height={340} fill="#1b1f45" />
    {WINDOWS.map((w, i) => (
      <rect key={i} x={w.x} y={w.y - 360} width={46} height={52} fill={w.lit ? "#ffd36b" : "#2d3270"} />
    ))}
    <rect x={0} y={GROUND_Y} width={W} height={H - GROUND_Y} fill="#262a52" />
    <rect x={0} y={GROUND_Y} width={W} height={14} fill="#1c2042" />
  </svg>
);

export { GROUND_Y };
