"""Benchmark a voice before it is allowed anywhere near a real video.

    cd apps/api
    python -m tools.benchmark_tts --voice piper-bn-google

For every test sentence it synthesizes audio, times it, and writes the WAV files and a
report with empty score columns. Speed and length are measured here; pronunciation and
naturalness cannot be measured by a program, so a native speaker must listen and fill in
the scores. Only then set "verified": true for the voice in models/voices.json.
"""
import argparse
import resource
import sys
import time
from pathlib import Path
from typing import List, Optional

from app.config import ROOT_DIR
from app.tts.base import TTSSynthesisError, TTSUnavailableError
from app.tts.registry import VoiceRegistry, load_voice_specs
from app.voice_engine.audio import AudioProcessor, wav_duration
from app.voice_engine.emotion import Prosody
from app.voice_engine.pronunciation import Pronunciation, SEED_ENTRIES, load_entries
from app.voice_engine.qa import count_letters
from app.voice_engine.speech import SpeechPrep
from app.voice_engine.text import normalize_text

# (label, text). Each Bengali sentence targets something that commonly goes wrong.
SENTENCES = {
    "bn": [
        ("plain", "আজ সকালে নদীর পাড়ে অনেক কুয়াশা ছিল।"),
        ("comma and conjunction", "রহিম ধীরে ধীরে পানিতে পা রাখল, আর নীলা তার হাত শক্ত করে ধরে রইল।"),
        ("question", "তুমি কি সত্যিই এই নদী পার হতে পারবে?"),
        ("exclamation", "থামো! ওদিকে যেও না!"),
        ("conjunct letters", "বিদ্যালয়ের ছাত্রছাত্রীরা সংস্কৃত ও বাংলা সাহিত্যের প্রতিযোগিতায় অংশগ্রহণ করেছিল।"),
        ("number in words", "তিনশো পঁচিশ টাকা দিয়ে সে একটি ছোট নৌকা কিনল।"),
        ("long sentence", "গ্রামের মানুষ সন্ধ্যায় মসজিদ আর মন্দিরের সামনে জড়ো হলো, কারণ বন্যার খবর এসেছিল, "
                          "আর সবাই জানতে চাইছিল পানি কতটা বাড়বে এবং কখন নামবে।"),
    ],
    "en": [
        ("plain", "The river had swallowed the road overnight."),
        ("comma and conjunction", "Rahim stepped into the water slowly, and Nila held his hand tightly."),
        ("question", "Do you really think you can cross this river?"),
        ("exclamation", "Stop! Do not go that way!"),
        ("abbreviation", "Mr. Rahim and Dr. Karim arrived at 5 p.m. on Monday."),
        ("long sentence", "The villagers gathered in front of the old mosque at dusk because news of the flood had "
                          "arrived, and everyone wanted to know how high the water would rise and when it would fall."),
    ],
}


# The "golden" set: the kinds of line the Golden Story needs read well, for the voice bake-off (Phase 9.9). They are
# sample lines taken from the update plan, not the story's exact words: a question, a dialogue exchange, a stack of
# short questions, a digit ("২টা", which text preparation must turn into words), English words inside Bengali, and
# a long narration sentence. Replace them with lines from the real stories when those are fixed.
GOLDEN = {
    "bn": [
        ("dialogue question", "তুই এত চিন্তা করিস কেন?"),
        ("dialogue reply", "সবাই একই পথে হাঁটলে নতুন রাস্তা কে বানাবে?"),
        ("stacked questions", "মানুষ কী বলবে? সমাজ কী ভাববে? পরিবার? অন্যরা?"),
        ("digit in text", "রাত ২টা। শহর নীরব, কিন্তু মাথায় হাজারো চিন্তা।"),
        ("english words", "My Life, My Rules মানে দায়িত্ব।"),
        ("narration", "জানালার পাশে বসে সে আকাশের দিকে তাকিয়ে ভাবছিল, জীবনে সে আসলে কী চায়?"),
    ],
    "en": [],
}
CASE_SETS = {"basic": SENTENCES, "golden": GOLDEN}


def _model_size(spec) -> str:
    """The size of the voice's model file on disk, when `model` is a file."""
    path = Path(spec.model) if spec.model else None
    if path is not None and path.is_file():
        return f" ({path.stat().st_size / 1024 / 1024:.0f} MB on disk)"
    return ""


def _peak_memory_mb() -> float:
    """The most memory this process has used so far. Run one voice per process so the number is that voice's."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 1024 / 1024 if sys.platform == "darwin" else peak / 1024  # bytes on macOS, kilobytes on Linux


def run_benchmark(registry: VoiceRegistry, voice_id: str, out_dir: Path, case_set: str = "basic",
                  pronunciation_path: Optional[Path] = None) -> Path:
    """Synthesize every test sentence for `voice_id`; return the path of the report."""
    spec = registry.get(voice_id)
    if spec is None:
        raise SystemExit(f"Unknown voice '{voice_id}'.")
    cases = CASE_SETS[case_set].get(spec.language) or []
    if not cases:
        raise SystemExit(f"The '{case_set}' set has no lines for language '{spec.language}'.")
    engine = registry.engine(voice_id)
    status = engine.health()
    if not status.available:
        raise SystemExit(f"Voice '{voice_id}' is not available: {status.detail}")
    out_dir.mkdir(parents=True, exist_ok=True)

    lines: List[str] = [
        f"# TTS benchmark: {spec.label}", "",
        f"- Voice id: `{spec.id}`", f"- Engine: {spec.engine}", f"- Language: {spec.language}",
        f"- Model: `{spec.model or 'none'}`{_model_size(spec)}", f"- License note: {spec.license or 'not recorded'}",
        f"- Test set: {case_set}", "",
        "Speed is measured. Pronunciation and naturalness (1 poor to 5 excellent) are scored by a "
        "native speaker who listens to each file.", "",
        "The voice is given the *spoken* text, as in a real video (numbers in words, the pronunciation dictionary), "
        "so a line such as \"রাত ২টা\" is tested the way it will be used.", "",
        "| # | Case | Characters | Audio (s) | Time (s) | Real-time factor | Letters/s | Pronunciation | Naturalness | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    speech = SpeechPrep(spec.language, pronunciation=Pronunciation(load_entries(pronunciation_path) or SEED_ENTRIES))
    processor = AudioProcessor()
    rates: List[float] = []
    for number, (label, text) in enumerate(cases, start=1):
        spoken = speech.apply(normalize_text(text, spec.language))
        started = time.perf_counter()
        try:
            wav = engine.synthesize(spoken)
        except (TTSSynthesisError, TTSUnavailableError) as exc:
            lines.append(f"| {number} | {label} | {len(text)} | failed | | | | | | {exc} |")
            continue
        elapsed = time.perf_counter() - started
        duration = wav_duration(wav)
        # The pace the audio check uses is measured on trimmed audio, as in a real video; without ffmpeg the raw length is used.
        spoken_seconds = wav_duration(processor.process(wav, Prosody())) if processor.available() else duration
        (out_dir / f"{number:02d}-{label.replace(' ', '-')}.wav").write_bytes(wav)
        factor = elapsed / duration if duration else float("inf")
        rate = count_letters(spoken) / spoken_seconds if spoken_seconds > 0.2 else 0.0
        if rate:
            rates.append(rate)
        lines.append(f"| {number} | {label} | {len(text)} | {duration:.2f} | {elapsed:.2f} | {factor:.2f} | "
                     f"{rate:.1f} | | | |")
    if rates:
        rates.sort()
        median = rates[len(rates) // 2] if len(rates) % 2 else (rates[len(rates) // 2 - 1] + rates[len(rates) // 2]) / 2
        lines += ["", f"- Median pace: **{median:.1f} letters per second.** After listening, put `\"chars_per_second\": {median:.1f}` "
                  "on this voice in models/voices.json: the audio check of every line uses it as the voice's normal pace "
                  "(a line more than 35% faster or slower is flagged)."]
    lines += ["", f"- Peak memory of this process: {_peak_memory_mb():.0f} MB (includes loading the voice)", "",
              "A real-time factor below 1 means the voice is generated faster than it plays.", "",
              "Decision (fill in after listening): accept / reject", "",
              "Reviewer and date:", ""]
    report = out_dir / "report.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    return report


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Benchmark one TTS voice.")
    parser.add_argument("--voice", required=True, help="voice id from models/voices.json")
    parser.add_argument("--voices-config", default=str(ROOT_DIR / "models" / "voices.json"))
    parser.add_argument("--piper-binary", default="piper")
    parser.add_argument("--out", help="output folder (default: storage/benchmarks/<voice>[-golden])")
    parser.add_argument("--set", dest="case_set", choices=sorted(CASE_SETS), default="basic",
                        help="basic: general test sentences; golden: the lines the Golden Story needs (voice bake-off)")
    args = parser.parse_args(argv)
    registry = VoiceRegistry(load_voice_specs(Path(args.voices_config)), piper_binary=args.piper_binary)
    suffix = "" if args.case_set == "basic" else f"-{args.case_set}"
    out_dir = Path(args.out) if args.out else ROOT_DIR / "storage" / "benchmarks" / f"{args.voice}{suffix}"
    print(f"Report written to {run_benchmark(registry, args.voice, out_dir, args.case_set, ROOT_DIR / 'models' / 'pronunciation.bn.json')}")


if __name__ == "__main__":
    main()
