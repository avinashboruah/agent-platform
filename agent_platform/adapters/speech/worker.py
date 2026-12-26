"""Private JSON-lines speech worker; run with the isolated Python 3.12 environment.

Only `prepare` downloads models. `serve` is offline and never executes agent tools.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import os
import shutil
import sys
import time
from importlib import import_module
from pathlib import Path
from typing import Any

MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_AUDIO_SECONDS = 60
MAX_TEXT_CHARS = 2000
MAX_SPEECH_SAMPLES = 24000 * 120
STT_REPO = "Systran/faster-whisper-small"
TTS_REPO = "hexgrad/Kokoro-82M"
VOICE = "af_heart"


class SpeechInputError(ValueError):
    pass


class Models:
    def __init__(self, cache: Path, paths: dict[str, Any] | None = None) -> None:
        self.cache = cache
        self.stt: Any = None
        self.tts: Any = None
        self.voice: Any = None
        self.paths = paths if paths is not None else json.loads((cache / "ready.json").read_text())

    def transcribe(self, encoded: str) -> str:
        import av

        np = import_module("numpy")
        WhisperModel = import_module("faster_whisper").WhisperModel

        raw = base64.b64decode(encoded, validate=True)
        if not raw or len(raw) > MAX_AUDIO_BYTES:
            raise SpeechInputError("Voice message must be at most 5 MB.")
        # Decode incrementally: compressed uploads must not expand without a bound.
        pieces = []
        samples = 0
        try:
            with av.open(io.BytesIO(raw), mode="r") as container:
                stream = container.streams.audio[0]
                stream.codec_context.thread_count = 1
                resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
                for frame in container.decode(stream):
                    for chunk in resampler.resample(frame):
                        samples += chunk.samples
                        if samples > 16000 * MAX_AUDIO_SECONDS:
                            raise SpeechInputError("Voice messages are limited to 60 seconds.")
                        pieces.append(chunk.to_ndarray().flatten())
                for chunk in resampler.resample(None):
                    samples += chunk.samples
                    pieces.append(chunk.to_ndarray().flatten())
        except SpeechInputError:
            raise
        except Exception:
            raise SpeechInputError(
                "This recording could not be decoded. Try recording again."
            ) from None
        if not pieces or samples > 16000 * MAX_AUDIO_SECONDS:
            raise SpeechInputError("Record between 1 and 60 seconds of speech.")
        audio = np.concatenate(pieces).astype(np.float32) / 32768.0
        if self.stt is None:
            self.stt = WhisperModel(
                self.paths["stt"],
                device="cpu",
                compute_type="int8",
                cpu_threads=4,
                num_workers=1,
                local_files_only=True,
            )
        segments, _ = self.stt.transcribe(
            audio, language="en", beam_size=3, vad_filter=True, condition_on_previous_text=False
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        if not text or len(text) > MAX_TEXT_CHARS:
            raise SpeechInputError(
                "No clear speech detected, or message too long. Try again or type."
            )
        return text

    def synthesize(self, text: str) -> str:
        np = import_module("numpy")
        sf = import_module("soundfile")
        torch = import_module("torch")
        kokoro = import_module("kokoro")
        KModel, KPipeline = kokoro.KModel, kokoro.KPipeline

        if not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise SpeechInputError("Playback supports 1 to 2000 characters.")
        if self.tts is None:
            torch.set_num_threads(4)
            model = (
                KModel(
                    repo_id=TTS_REPO,
                    config=str(Path(self.paths["tts"]) / "config.json"),
                    model=str(Path(self.paths["tts"]) / "kokoro-v1_0.pth"),
                )
                .to("cpu")
                .eval()
            )
            self.tts = KPipeline(lang_code="a", repo_id=TTS_REPO, model=model, device="cpu")
            self.voice = torch.load(
                str(Path(self.paths["tts"]) / "voices" / f"{VOICE}.pt"),
                map_location="cpu",
                weights_only=True,
            )
        chunks = []
        samples = 0
        for _, _, audio in self.tts(text, voice=self.voice, speed=1):
            if audio is None:
                continue
            chunk = audio.detach().cpu().numpy()
            samples += len(chunk)
            if samples > MAX_SPEECH_SAMPLES:
                raise SpeechInputError("Reply is too long for playback. Play a shorter reply.")
            chunks.append(chunk)
        if not chunks:
            raise SpeechInputError("No speech could be generated from this reply.")
        output = io.BytesIO()
        sf.write(output, np.concatenate(chunks), 24000, format="WAV", subtype="PCM_16")
        return base64.b64encode(output.getvalue()).decode("ascii")


def prepare(cache: Path) -> None:
    if not shutil.which("espeak-ng"):
        raise RuntimeError("Install espeak-ng on this machine before preparing local speech.")
    snapshot_download = import_module("huggingface_hub").snapshot_download

    cache.mkdir(parents=True, exist_ok=True)
    # Download only inference files and the selected voice, not sample recordings.
    stt = snapshot_download(
        STT_REPO,
        cache_dir=str(cache / "hf"),
        allow_patterns=["model.bin", "config.json", "tokenizer.json", "vocabulary.*"],
    )
    tts = snapshot_download(
        TTS_REPO,
        cache_dir=str(cache / "hf"),
        allow_patterns=["config.json", "kokoro-v1_0.pth", f"voices/{VOICE}.pt"],
    )
    paths = {"stt": stt, "tts": tts, "voice": VOICE, "language": "en"}
    # Warm pronunciation resources during explicit setup, never on a user's recording.
    with contextlib.redirect_stdout(sys.stderr):
        KPipeline = import_module("kokoro").KPipeline

        pipeline = KPipeline(lang_code="a", repo_id=TTS_REPO, model=False)
        list(pipeline("Speech setup complete."))
        # A cache marker must mean both engines actually load and process audio.
        models = Models(cache, paths=paths)
        started = time.perf_counter()
        sample = models.synthesize("Speech setup complete.")
        tts_seconds = time.perf_counter() - started
        started = time.perf_counter()
        models.transcribe(sample)
        paths["smoke_test"] = {
            "tts_seconds": tts_seconds,
            "stt_seconds": time.perf_counter() - started,
        }
    temporary = cache / "ready.json.tmp"
    temporary.write_text(json.dumps(paths))
    temporary.chmod(0o600)
    temporary.replace(cache / "ready.json")
    print("Speech models cached. Models will load on first use.")


def serve(cache: Path) -> None:
    os.environ.update({"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"})
    with contextlib.redirect_stdout(sys.stderr):
        models = Models(cache)
    for line in sys.stdin.buffer:
        request_id = None
        try:
            if len(line) > MAX_AUDIO_BYTES * 2:
                raise SpeechInputError("Speech request is too large.")
            request = json.loads(line)
            request_id = request["id"]
            value = request["value"]
            if not isinstance(value, str):
                raise SpeechInputError("Invalid speech request.")
            with contextlib.redirect_stdout(sys.stderr):
                if request["op"] == "transcribe":
                    result = {"text": models.transcribe(value)}
                elif request["op"] == "synthesize":
                    result = {"audio": models.synthesize(value)}
                else:
                    raise SpeechInputError("Unknown speech operation.")
            response = {"id": request_id, "ok": True, **result}
        except SpeechInputError as exc:
            response = {"id": request_id, "ok": False, "error": str(exc)}
        except Exception:
            response = {
                "id": request_id,
                "ok": False,
                "error": "Local speech failed. Check worker dependencies "
                "and prepare the models again.",
            }
        print(json.dumps(response), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "serve"))
    parser.add_argument("--cache", type=Path, default=Path(".local/speech-models"))
    args = parser.parse_args()
    cache = args.cache.resolve()
    os.environ["HF_HOME"] = str(cache / "hf-home")
    if args.command == "prepare":
        prepare(cache)
    else:
        serve(cache)


if __name__ == "__main__":
    main()
