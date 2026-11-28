"""Benchmark a voice before it is allowed anywhere near a real video.

    cd apps/api
    python -m tools.benchmark_tts --voice piper-bn-google

For every test sentence it synthesizes audio, times it, and writes the WAV files and a
report with empty score columns. Speed and length are measured here; pronunciation and
naturalness cannot be measured by a program, so a native speaker must listen and fill in
the scores. Only then set "verified": true for the voice in models/voices.json.
"""
import argparse
import time
from pathlib import Path
from typing import List, Optional

from app.config import ROOT_DIR
from app.tts.base import TTSSynthesisError, TTSUnavailableError
from app.tts.registry import VoiceRegistry, load_voice_specs
from app.voice_engine.audio import wav_duration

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


def run_benchmark(registry: VoiceRegistry, voice_id: str, out_dir: Path) -> Path:
    """Synthesize every test sentence for `voice_id`; return the path of the report."""
    spec = registry.get(voice_id)
    if spec is None:
        raise SystemExit(f"Unknown voice '{voice_id}'.")
    engine = registry.engine(voice_id)
    status = engine.health()
    if not status.available:
        raise SystemExit(f"Voice '{voice_id}' is not available: {status.detail}")
    out_dir.mkdir(parents=True, exist_ok=True)

    lines: List[str] = [
        f"# TTS benchmark: {spec.label}", "",
        f"- Voice id: `{spec.id}`", f"- Engine: {spec.engine}", f"- Language: {spec.language}",
        f"- Model: `{spec.model or 'none'}`", f"- License note: {spec.license or 'not recorded'}", "",
        "Speed is measured. Pronunciation and naturalness (1 poor to 5 excellent) are scored by a "
        "native speaker who listens to each file.", "",
        "| # | Case | Characters | Audio (s) | Time (s) | Real-time factor | Pronunciation | Naturalness | Notes |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for number, (label, text) in enumerate(SENTENCES[spec.language], start=1):
        started = time.perf_counter()
        try:
            wav = engine.synthesize(text)
        except (TTSSynthesisError, TTSUnavailableError) as exc:
            lines.append(f"| {number} | {label} | {len(text)} | failed | | | | | {exc} |")
            continue
        elapsed = time.perf_counter() - started
        duration = wav_duration(wav)
        (out_dir / f"{number:02d}-{label.replace(' ', '-')}.wav").write_bytes(wav)
        factor = elapsed / duration if duration else float("inf")
        lines.append(f"| {number} | {label} | {len(text)} | {duration:.2f} | {elapsed:.2f} | {factor:.2f} | | | |")
    lines += ["", "A real-time factor below 1 means the voice is generated faster than it plays.", "",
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
    parser.add_argument("--out", help="output folder (default: storage/benchmarks/<voice>)")
    args = parser.parse_args(argv)
    registry = VoiceRegistry(load_voice_specs(Path(args.voices_config)), piper_binary=args.piper_binary)
    out_dir = Path(args.out) if args.out else ROOT_DIR / "storage" / "benchmarks" / args.voice
    print(f"Report written to {run_benchmark(registry, args.voice, out_dir)}")


if __name__ == "__main__":
    main()
