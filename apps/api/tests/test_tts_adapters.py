import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
import wave
from pathlib import Path

from app.tts.base import TTSSynthesisError, TTSUnavailableError, VoiceSpec
from app.tts.mms import MmsEngine
from app.tts.piper import PiperEngine
from app.tts.placeholder import PlaceholderEngine
from app.tts.registry import (
    BUILTIN_VOICES, UnknownVoiceError, VoiceConfigError, VoiceRegistry, load_voice_specs,
)
from app.voice_engine.audio import wav_duration, wav_info


def spec(engine="piper", **kw) -> VoiceSpec:
    return VoiceSpec(id=kw.pop("id", "v"), label="V", engine=engine, language=kw.pop("language", "en"), **kw)


class PlaceholderTests(unittest.TestCase):
    def test_duration_grows_with_text_and_is_valid_wav(self):
        engine = PlaceholderEngine(spec("placeholder"))
        short, long = engine.synthesize("hello"), engine.synthesize("hello there my good friend")
        self.assertGreater(wav_duration(long), wav_duration(short))
        self.assertEqual(wav_info(short)[:2], (1, 2))

    def test_empty_text_is_an_error(self):
        with self.assertRaises(TTSSynthesisError):
            PlaceholderEngine(spec("placeholder")).synthesize("   ")

    def test_is_always_available(self):
        self.assertTrue(PlaceholderEngine(spec("placeholder")).health().available)


class FakeRun:
    """A stand-in for subprocess.run that records the command and writes the -f file."""

    def __init__(self, returncode=0, stderr=b"", write=True, raises=None):
        self.returncode, self.stderr, self.write, self.raises = returncode, stderr, write, raises
        self.command, self.input = None, None

    def __call__(self, command, input=None, capture_output=True, timeout=None):
        self.command, self.input = command, input
        if self.raises:
            raise self.raises
        if self.write:
            Path(command[command.index("-f") + 1]).write_bytes(PlaceholderEngine(spec("placeholder")).synthesize("x y"))
        return subprocess.CompletedProcess(command, self.returncode, stdout=b"", stderr=self.stderr)


class PiperTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.model = Path(tmp.name) / "voice.onnx"
        self.model.write_bytes(b"model")
        self.binary = sys.executable  # any real executable, so the availability check passes

    def engine(self, runner, **kw):
        return PiperEngine(spec(model=str(self.model), **kw), binary=self.binary, runner=runner)

    def test_builds_the_command_and_sends_text_on_stdin(self):
        run = FakeRun()
        wav = self.engine(run, config="voice.onnx.json", speaker=3).synthesize("Hello world.")
        self.assertEqual(run.input, "Hello world.".encode("utf-8"))
        command = run.command
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[command.index("-m") + 1], str(self.model))
        self.assertEqual(command[command.index("-c") + 1], "voice.onnx.json")
        self.assertEqual(command[command.index("-s") + 1], "3")
        self.assertGreater(wav_duration(wav), 0)

    def test_optional_flags_are_left_out(self):
        run = FakeRun()
        self.engine(run).synthesize("Hi.")
        self.assertNotIn("-c", run.command)
        self.assertNotIn("-s", run.command)

    def test_bengali_text_is_sent_as_utf8(self):
        run = FakeRun()
        self.engine(run, language="bn").synthesize("আমি যাব।")
        self.assertEqual(run.input.decode("utf-8"), "আমি যাব।")

    def test_failure_modes(self):
        with self.assertRaisesRegex(TTSSynthesisError, "code 3.*boom"):
            self.engine(FakeRun(returncode=3, stderr=b"boom")).synthesize("Hi.")
        with self.assertRaisesRegex(TTSSynthesisError, "no audio"):
            self.engine(FakeRun(write=False)).synthesize("Hi.")
        with self.assertRaisesRegex(TTSSynthesisError, "longer than"):
            self.engine(FakeRun(raises=subprocess.TimeoutExpired("piper", 1))).synthesize("Hi.")
        with self.assertRaises(TTSUnavailableError):
            self.engine(FakeRun(raises=FileNotFoundError("gone"))).synthesize("Hi.")

    def test_health_reports_missing_binary_and_model(self):
        missing_binary = PiperEngine(spec(model=str(self.model)), binary="no-such-piper-program")
        self.assertFalse(missing_binary.health().available)
        self.assertIn("no-such-piper-program", missing_binary.health().detail)
        missing_model = PiperEngine(spec(model=str(self.model) + ".gone"), binary=self.binary)
        self.assertFalse(missing_model.health().available)
        self.assertTrue(self.engine(FakeRun()).health().available)
        with self.assertRaises(TTSUnavailableError):
            missing_model.synthesize("Hi.")

    @unittest.skipIf(os.name == "nt", "uses a POSIX-style fake program")
    def test_runs_a_real_subprocess(self):
        script = Path(self.model.parent) / "fake_piper.py"
        script.write_text(textwrap.dedent("""
            import sys, wave
            out = sys.argv[sys.argv.index("-f") + 1]
            text = sys.stdin.buffer.read().decode("utf-8")
            with wave.open(out, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
                w.writeframes(b"\\x01\\x01" * (16000 * len(text) // 10))
        """))
        engine = PiperEngine(spec(model=str(self.model)), binary=f'"{sys.executable}" "{script}"')
        wav = engine.synthesize("a" * 50)
        self.assertEqual(wav_info(wav)[2], 16000)
        self.assertAlmostEqual(wav_duration(wav), 5.0, places=2)


class MmsTests(unittest.TestCase):
    def test_converts_float_samples_to_wav_and_loads_once(self):
        loads = []

        def loader(model_id, local_only):
            loads.append((model_id, local_only))
            return lambda text: ([0.0, 0.5, -0.5, 2.0, -3.0] * 3200, 16000)

        engine = MmsEngine(spec("mms", model="facebook/mms-tts-ben", language="bn"), local_files_only=True, loader=loader)
        wav = engine.synthesize("আমি")
        engine.synthesize("তুমি")
        self.assertEqual(loads, [("facebook/mms-tts-ben", True)])
        self.assertEqual(wav_info(wav)[:3], (1, 2, 16000))
        self.assertAlmostEqual(wav_duration(wav), 1.0, places=3)
        with wave.open(io.BytesIO(wav), "rb") as reader:
            frames = reader.readframes(5)
        values = [int.from_bytes(frames[i:i + 2], "little", signed=True) for i in range(0, 10, 2)]
        self.assertEqual(values, [0, 16383, -16383, 32767, -32767])  # out-of-range samples are clipped

    def test_model_errors_become_synthesis_errors(self):
        def loader(model_id, local_only):
            def speak(text):
                raise RuntimeError("bad token")
            return speak

        with self.assertRaisesRegex(TTSSynthesisError, "bad token"):
            MmsEngine(spec("mms", model="m"), loader=loader).synthesize("x")

    def test_empty_audio_is_an_error(self):
        with self.assertRaises(TTSSynthesisError):
            MmsEngine(spec("mms", model="m"), loader=lambda m, l: (lambda t: ([], 16000))).synthesize("x")

    def test_unavailable_loader_error_propagates(self):
        def loader(model_id, local_only):
            raise TTSUnavailableError("no torch")

        with self.assertRaises(TTSUnavailableError):
            MmsEngine(spec("mms", model="m"), loader=loader).synthesize("x")


class RegistryConfigTests(unittest.TestCase):
    def write(self, data) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "models" / "voices.json"
        path.parent.mkdir()
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return path

    def test_missing_file_gives_only_the_builtin_voices(self):
        self.assertEqual(load_voice_specs(Path("/no/such/voices.json")), list(BUILTIN_VOICES))
        self.assertEqual(load_voice_specs(None), list(BUILTIN_VOICES))

    def test_valid_file(self):
        path = self.write({"voices": [
            {"id": "p-bn", "label": "Piper bn", "engine": "piper", "language": "bn",
             "model": "piper/bn.onnx", "config": "piper/bn.onnx.json", "speaker": 2, "verified": True, "license": "CC BY-SA 4.0"},
            {"id": "m-en", "label": "MMS en", "engine": "mms", "language": "en", "model": "facebook/mms-tts-eng"},
        ]})
        specs = load_voice_specs(path)
        self.assertEqual([s.id for s in specs][:2], ["placeholder-bn", "placeholder-en"])
        piper, mms = specs[2], specs[3]
        self.assertEqual(piper.model, str(path.parent / "piper" / "bn.onnx"))  # relative to the config file
        self.assertEqual(piper.config, str(path.parent / "piper" / "bn.onnx.json"))
        self.assertEqual((piper.speaker, piper.verified, piper.license), (2, True, "CC BY-SA 4.0"))
        self.assertEqual(mms.model, "facebook/mms-tts-eng")  # a model id is not a path
        self.assertFalse(mms.verified)

    def test_invalid_files_are_rejected_with_a_clear_message(self):
        base = {"id": "x", "label": "X", "engine": "piper", "language": "bn", "model": "m.onnx"}
        cases = {
            "not json": "{oops",
            "no voices list": {"voices": {}},
            "missing label": {"voices": [{**base, "label": ""}]},
            "bad engine": {"voices": [{**base, "engine": "magic"}]},
            "bad language": {"voices": [{**base, "language": "fr"}]},
            "piper without model": {"voices": [{**base, "model": ""}]},
            "bad speaker": {"voices": [{**base, "speaker": -1}]},
            "duplicate id": {"voices": [base, base]},
            "clashes with builtin": {"voices": [{**base, "id": "placeholder-bn"}]},
        }
        for name, data in cases.items():
            with self.subTest(name), self.assertRaises(VoiceConfigError):
                load_voice_specs(self.write(data))


class RegistryTests(unittest.TestCase):
    def test_engines_are_created_once_and_unknown_voices_raise(self):
        registry = VoiceRegistry(list(BUILTIN_VOICES))
        self.assertIs(registry.engine("placeholder-en"), registry.engine("placeholder-en"))
        with self.assertRaises(UnknownVoiceError):
            registry.engine("nope")
        self.assertIsNone(registry.get("nope"))

    def test_describe_includes_health(self):
        specs = [*BUILTIN_VOICES, spec("piper", id="piper-x", model="/no/model.onnx")]
        described = {v["id"]: v for v in VoiceRegistry(specs, piper_binary="no-such-piper").describe()}
        self.assertTrue(described["placeholder-bn"]["available"])
        self.assertFalse(described["piper-x"]["available"])
        self.assertFalse(described["piper-x"]["verified"])

    def test_factories_can_be_replaced(self):
        made = []
        registry = VoiceRegistry(list(BUILTIN_VOICES), factories={"placeholder": lambda v: made.append(v.id) or PlaceholderEngine(v)})
        registry.engine("placeholder-bn")
        self.assertEqual(made, ["placeholder-bn"])


if __name__ == "__main__":
    unittest.main()
