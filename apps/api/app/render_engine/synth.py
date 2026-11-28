"""Music pads and ambient sound made by FFmpeg's signal generators.

Nothing is downloaded and nothing is licensed: a pad is a few sine waves per chord, softened
and given a little echo; the ambient sounds are filtered noise. They are meant to sit far
under the narration, not to be listened to on their own. A real music file can replace the
pads (settings: music = file).
"""
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from app.render_engine.ffmpeg_run import run_ffmpeg

SAMPLE_RATE = 48000
CHORD_SECONDS = 10.0
CHORD_OVERLAP = 2.0
LOOP_SECONDS = 4 * CHORD_SECONDS - 3 * CHORD_OVERLAP  # four chords, each melting into the next


def hz(midi: int) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


# chords (MIDI note numbers), filter cut-off, slow tremolo (rate Hz, depth)
PADS: Dict[str, dict] = {
    "neutral": {"chords": [[48, 55, 62, 64], [47, 55, 62, 67], [45, 52, 57, 60], [41, 53, 57, 60]], "cutoff": 1800, "trem": (0.2, 0.15)},
    "calm": {"chords": [[48, 55, 59, 64], [45, 52, 55, 60], [41, 48, 57, 64], [43, 50, 55, 62]], "cutoff": 1500, "trem": (0.15, 0.12)},
    "happy": {"chords": [[60, 64, 67, 71], [57, 64, 67, 72], [53, 60, 65, 69], [55, 62, 67, 71]], "cutoff": 2600, "trem": (0.3, 0.12)},
    "hopeful": {"chords": [[48, 55, 64, 67], [43, 50, 59, 67], [45, 52, 60, 64], [41, 48, 57, 65]], "cutoff": 2200, "trem": (0.25, 0.12)},
    "sad": {"chords": [[45, 52, 60, 64], [41, 48, 57, 64], [38, 45, 53, 60], [40, 47, 55, 59]], "cutoff": 1300, "trem": (0.12, 0.15)},
    "tense": {"chords": [[38, 45, 51, 57], [38, 45, 50, 56], [37, 44, 50, 55], [38, 45, 51, 58]], "cutoff": 1100, "trem": (5.5, 0.30)},
    "fearful": {"chords": [[36, 43, 49, 54], [36, 42, 49, 55], [35, 42, 48, 54], [36, 43, 49, 56]], "cutoff": 1400, "trem": (7.0, 0.40)},
    "angry": {"chords": [[38, 45, 50, 57], [36, 43, 48, 55], [34, 41, 46, 53], [36, 43, 48, 55]], "cutoff": 1800, "trem": (4.0, 0.30)},
    "surprised": {"chords": [[60, 67, 71, 74], [58, 65, 69, 74], [60, 64, 67, 71], [62, 67, 71, 76]], "cutoff": 2800, "trem": (0.4, 0.15)},
    "determined": {"chords": [[40, 47, 52, 59], [36, 43, 52, 55], [43, 50, 55, 59], [38, 45, 50, 57]], "cutoff": 1800, "trem": (0.3, 0.10)},
}

# Level correction (dB) that brings every pad to a mean level of -24 dBFS and every ambient
# sound to -30 dBFS, measured with FFmpeg's volumedetect on the raw output. The user-facing
# volume is applied on top of this, so the sliders mean the same thing for every sound.
PAD_LEVEL_DB: Dict[str, float] = {
    "neutral": -2.1, "calm": -1.8, "happy": -1.0, "hopeful": -1.9, "sad": -1.9, "tense": -2.0,
    "fearful": -0.5, "angry": -2.3, "surprised": -1.3, "determined": -3.0,
}
AMBIENCE_LEVEL_DB: Dict[str, float] = {
    "rain": -2.2, "water": -6.2, "waves": -6.2, "wind": 3.0, "wind_soft": 2.0, "city": -8.7,
    "room": -8.0, "crickets": -0.4,
}

# id: (source, filters)
AMBIENCE: Dict[str, Tuple[str, str]] = {
    "rain": ("anoisesrc=color=pink:amplitude=0.6:sample_rate={sr}:duration={d}",
             "highpass=f=600,lowpass=f=9000,tremolo=f=0.35:d=0.15"),
    "water": ("anoisesrc=color=brown:amplitude=0.7:sample_rate={sr}:duration={d}",
              "highpass=f=90,lowpass=f=1100,tremolo=f=0.8:d=0.25"),
    "waves": ("anoisesrc=color=brown:amplitude=0.7:sample_rate={sr}:duration={d}",
              "lowpass=f=700,tremolo=f=0.11:d=0.8"),
    "wind": ("anoisesrc=color=pink:amplitude=0.6:sample_rate={sr}:duration={d}",
             "bandpass=f=500:width_type=h:w=700,tremolo=f=0.17:d=0.7"),
    "wind_soft": ("anoisesrc=color=pink:amplitude=0.6:sample_rate={sr}:duration={d}",
                  "bandpass=f=420:width_type=h:w=500,tremolo=f=0.13:d=0.5"),
    "city": ("anoisesrc=color=brown:amplitude=0.7:sample_rate={sr}:duration={d}",
             "lowpass=f=1500,tremolo=f=0.4:d=0.2"),
    "room": ("anoisesrc=color=brown:amplitude=0.7:sample_rate={sr}:duration={d}", "lowpass=f=250"),
    "crickets": ("aevalsrc=exprs='0.35*sin(2*PI*4400*t)*max(0,sin(2*PI*14*t))*(0.55+0.45*sin(2*PI*0.3*t))"
                 "+0.25*sin(2*PI*5100*t)*max(0,sin(2*PI*11*t+1))*(0.55+0.45*sin(2*PI*0.21*t+2))':"
                 "sample_rate={sr}:duration={d}",
                 "highpass=f=3000,aecho=0.8:0.5:70:0.3"),
}


def _pad_expression(chord: List[int]) -> str:
    """Left|right sines of the chord; the right side is a hair out of tune for width."""
    def side(detune: float) -> str:
        parts = []
        for midi in chord:
            f = hz(midi) * detune
            parts.append(f"sin(2*PI*{f:.3f}*t)+0.35*sin(2*PI*{2 * f:.3f}*t)")
        return f"{0.5 / len(chord):.4f}*(" + "+".join(parts) + ")"
    return f"{side(1.0)}|{side(1.004)}"


def pad_loop_args(mood: str, out: Path) -> List[str]:
    pad = PADS.get(mood, PADS["neutral"])
    args: List[str] = []
    for chord in pad["chords"]:
        args += ["-f", "lavfi", "-i", f"aevalsrc=exprs='{_pad_expression(chord)}':sample_rate={SAMPLE_RATE}:duration={CHORD_SECONDS}"]
    fade = CHORD_OVERLAP
    prepared = []
    for index in range(4):
        prepared.append(f"[{index}:a]afade=t=in:d={fade},afade=t=out:st={CHORD_SECONDS - fade}:d={fade}[c{index}]")
    chain = (f"[c0][c1]acrossfade=d={fade}:c1=tri:c2=tri[x1];[x1][c2]acrossfade=d={fade}:c1=tri:c2=tri[x2];"
             f"[x2][c3]acrossfade=d={fade}:c1=tri:c2=tri[x3]")
    rate, depth = pad["trem"]
    tail = (f"[x3]lowpass=f={pad['cutoff']},tremolo=f={rate}:d={depth},aecho=0.8:0.6:90|180:0.25|0.15,"
            f"volume={PAD_LEVEL_DB.get(mood, 0.0):.2f}dB[out]")
    return args + ["-filter_complex", ";".join(prepared + [chain, tail]), "-map", "[out]",
                   "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out)]


def _bed_inputs(clips: List[dict], total: float, loops: Dict[str, Path], music_files: Dict[str, Path],
                kind: str) -> Tuple[List[str], List[str]]:
    """FFmpeg inputs and one filter chain per clip, each ending in a labelled stream placed in time."""
    inputs: List[str] = []
    chains: List[str] = []
    for index, clip in enumerate(clips):
        fade = float(clip.get("fade", 1.5))
        begin = max(0.0, clip["start"] - fade / 2)
        finish = min(total, clip["end"] + fade / 2)
        length = max(finish - begin, 0.2)
        fade_here = min(fade, length / 2)
        delay_ms = int(round(begin * 1000))
        if kind == "music" and clip.get("source") == "file":
            inputs += ["-stream_loop", "-1", "-i", str(music_files[clip["file"]])]
            head = (f"[{index}:a]aformat=sample_rates={SAMPLE_RATE}:channel_layouts=stereo,"
                    f"atrim=0:{length:.3f},loudnorm=I=-20:TP=-2:LRA=7,aresample={SAMPLE_RATE}")
        elif kind == "music":
            inputs += ["-stream_loop", "-1", "-i", str(loops[clip["mood"]])]
            head = f"[{index}:a]atrim=0:{length:.3f}"
        else:
            source, filters = AMBIENCE[clip["sound"]]
            inputs += ["-f", "lavfi", "-i", source.format(sr=SAMPLE_RATE, d=f"{length:.3f}")]
            level = AMBIENCE_LEVEL_DB.get(clip["sound"], 0.0)
            head = f"[{index}:a]{filters},volume={level:.2f}dB,aformat=sample_rates={SAMPLE_RATE}:channel_layouts=stereo"
        chains.append(f"{head},afade=t=in:d={fade_here:.3f},afade=t=out:st={length - fade_here:.3f}:d={fade_here:.3f},"
                      f"adelay={delay_ms}|{delay_ms}[b{index}]")
    return inputs, chains


def build_bed(clips: List[dict], total: float, out: Path, work: Path, *, kind: str, ffmpeg: str = "ffmpeg",
              music_files: Optional[Dict[str, Path]] = None,
              should_cancel: Optional[Callable[[], bool]] = None) -> Optional[Path]:
    """One stereo WAV, `total` seconds long, with every clip of the track in place."""
    if not clips:
        return None
    work.mkdir(parents=True, exist_ok=True)
    loops: Dict[str, Path] = {}
    if kind == "music":
        for mood in sorted({c["mood"] for c in clips if c.get("source") != "file"}):
            loop = work / f"pad-{mood}.wav"
            run_ffmpeg(pad_loop_args(mood, loop), ffmpeg=ffmpeg, should_cancel=should_cancel)
            loops[mood] = loop
    inputs, chains = _bed_inputs(clips, total, loops, music_files or {}, kind)
    labels = "".join(f"[b{i}]" for i in range(len(clips)))
    mix = f"{labels}amix=inputs={len(clips)}:normalize=0:duration=longest,apad=whole_dur={total:.3f},atrim=0:{total:.3f}[out]"
    run_ffmpeg([*inputs, "-filter_complex", ";".join(chains + [mix]), "-map", "[out]",
                "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out)],
               ffmpeg=ffmpeg, should_cancel=should_cancel)
    return out
