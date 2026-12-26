"""Async host boundary for a private, persistent local speech subprocess."""

from __future__ import annotations

import asyncio
import base64
import json
import os
from contextlib import suppress
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

MAX_AUDIO_BYTES = 5 * 1024 * 1024
MAX_AUDIO_SECONDS = 60
MAX_TEXT_CHARS = 2000
MAX_WAV_BYTES = 6 * 1024 * 1024
_ROOT = Path(__file__).resolve().parents[3]


class SpeechError(RuntimeError):
    """Safe error suitable for the authenticated speech API."""


class SpeechBackend(Protocol):
    @property
    def configured(self) -> bool: ...
    async def transcribe(self, audio: bytes) -> str: ...
    async def synthesize(self, text: str) -> bytes: ...
    async def close(self) -> None: ...


class LocalSpeechWorker:
    """One bounded job at a time; timeout/cancellation kills the worker before reuse."""

    def __init__(self, python: Path, cache: Path, *, timeout: float = 120) -> None:
        self.python, self.cache, self.timeout = python, cache, timeout
        self._process: asyncio.subprocess.Process | None = None
        self._lock = asyncio.Lock()
        self._closed = False

    @classmethod
    def from_environment(cls) -> LocalSpeechWorker:
        return cls(
            Path(
                os.environ.get(
                    "AGENT_PLATFORM_SPEECH_PYTHON",
                    str(_ROOT / "tools/speech-worker/.venv/bin/python"),
                )
            ),
            Path(
                os.environ.get("AGENT_PLATFORM_SPEECH_CACHE", str(_ROOT / ".local/speech-models"))
            ),
        )

    @property
    def configured(self) -> bool:
        return self.python.is_file() and (self.cache / "ready.json").is_file()

    async def _stop(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
            await process.wait()

    async def close(self) -> None:
        self._closed = True
        await self._stop()

    async def _request(self, operation: str, value: str) -> dict[str, Any]:
        if not self.configured or self._closed:
            raise SpeechError("Local speech is not ready. Complete the speech worker setup.")
        # Reject excess work instead of retaining a queue of private recordings.
        if self._lock.locked():
            raise SpeechError("Speech is busy. Please try again shortly.")
        async with self._lock:
            try:
                async with asyncio.timeout(self.timeout):
                    if self._process is None or self._process.returncode is not None:
                        # Speech code does not need model-provider keys or account credentials.
                        env = {
                            key: os.environ[key]
                            for key in ("PATH", "LANG", "LC_ALL", "LD_LIBRARY_PATH")
                            if key in os.environ
                        }
                        env.update(
                            {
                                "HF_HUB_OFFLINE": "1",
                                "TRANSFORMERS_OFFLINE": "1",
                                "PYTHONUNBUFFERED": "1",
                                "OMP_NUM_THREADS": "4",
                            }
                        )
                        self._process = await asyncio.create_subprocess_exec(
                            str(self.python),
                            "-m",
                            "agent_platform.adapters.speech.worker",
                            "serve",
                            "--cache",
                            str(self.cache.resolve()),
                            cwd=str(_ROOT),
                            env=env,
                            stdin=asyncio.subprocess.PIPE,
                            stdout=asyncio.subprocess.PIPE,
                            stderr=asyncio.subprocess.DEVNULL,
                            limit=MAX_WAV_BYTES * 2,
                        )
                    process = self._process
                    assert process.stdin is not None and process.stdout is not None
                    request_id = uuid4().hex
                    process.stdin.write(
                        json.dumps({"id": request_id, "op": operation, "value": value}).encode()
                        + b"\n"
                    )
                    await process.stdin.drain()
                    line = await process.stdout.readline()
                    result = json.loads(line)
                    if not isinstance(result, dict) or result.get("id") != request_id:
                        raise ValueError("Invalid speech worker response")
                    if not result.get("ok"):
                        raise SpeechError(str(result.get("error", "Speech processing failed.")))
                    return result
            except asyncio.CancelledError:
                await self._stop()
                raise
            except SpeechError:
                raise
            except Exception:
                await self._stop()
                raise SpeechError(
                    "Speech processing failed or timed out. Retry a shorter message."
                ) from None

    async def transcribe(self, audio: bytes) -> str:
        if not audio or len(audio) > MAX_AUDIO_BYTES:
            raise SpeechError("Record a voice message up to 60 seconds and 5 MB.")
        result = await self._request("transcribe", base64.b64encode(audio).decode("ascii"))
        text = result.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise SpeechError("No clear speech was detected. Try again or type your message.")
        return text.strip()

    async def synthesize(self, text: str) -> bytes:
        if not text.strip() or len(text) > MAX_TEXT_CHARS:
            raise SpeechError("Speech playback supports 1 to 2000 characters.")
        result = await self._request("synthesize", text)
        try:
            wav = base64.b64decode(result["audio"], validate=True)
            if not wav.startswith(b"RIFF") or not 44 <= len(wav) <= MAX_WAV_BYTES:
                raise ValueError
            return wav
        except ValueError, KeyError, TypeError:
            raise SpeechError("Speech worker returned invalid audio.") from None
