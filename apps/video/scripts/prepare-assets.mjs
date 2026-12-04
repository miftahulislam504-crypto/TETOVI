// Gets the test inputs ready: the bundled Bengali font, and a test narration and music made by FFmpeg.
// Nothing here is a real voice: the narration is tone bursts where the narrator "speaks" and one beep at 2.000 s,
// the moment the picture flashes white, so that the sync of sound and picture can be measured.
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const fontSource = join(root, "..", "..", "assets", "fonts", "HindSiliguri-Regular.ttf");
const seconds = 66; // enough for the 60-second speed test

mkdirSync(join(root, "public", "fonts"), { recursive: true });
mkdirSync(join(root, "public", "spike"), { recursive: true });
copyFileSync(fontSource, join(root, "public", "fonts", "HindSiliguri-Regular.ttf"));
console.log("font copied");

const ffmpeg = (args) => execFileSync("ffmpeg", ["-y", "-hide_banner", "-loglevel", "error", ...args], { stdio: "inherit" });

const narration = join(root, "public", "spike", "narration.wav");
if (!existsSync(narration)) {
  // Speech tone: 180 Hz, on from 0.4 s to 4.6 s of every 5 seconds. The beep: 1 kHz, 100 ms, at 2.000 s, much louder (FFmpeg's sine source is very quiet, so the gains are large).
  ffmpeg([
    "-f", "lavfi", "-i", `sine=frequency=180:sample_rate=48000:duration=${seconds}`,
    "-f", "lavfi", "-i", `sine=frequency=1000:sample_rate=48000:duration=0.1`,
    "-filter_complex",
    `[0:a]volume='if(between(mod(t,5),0.4,4.6),1.6,0)':eval=frame[speech];` +
      `[1:a]volume=6,adelay=2000,apad=whole_dur=${seconds}[beep];` +
      `[speech][beep]amix=inputs=2:normalize=0,aformat=channel_layouts=mono[out]`,
    "-map", "[out]", "-t", String(seconds), narration,
  ]);
  console.log("narration made");
}

const music = join(root, "public", "spike", "music.wav");
if (!existsSync(music)) {
  ffmpeg([
    "-f", "lavfi", "-i", `sine=frequency=110:sample_rate=48000:duration=${seconds}`,
    "-f", "lavfi", "-i", `sine=frequency=165:sample_rate=48000:duration=${seconds}`,
    "-f", "lavfi", "-i", `sine=frequency=220:sample_rate=48000:duration=${seconds}`,
    "-filter_complex", "[0:a][1:a][2:a]amix=inputs=3:normalize=0,volume=0.4,aformat=channel_layouts=stereo[out]",
    "-map", "[out]", "-t", String(seconds), music,
  ]);
  console.log("music made");
}
