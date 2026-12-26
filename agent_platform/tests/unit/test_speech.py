"""Audio endpoint security and worker lifecycle checks without model downloads."""

from __future__ import annotations

import asyncio
import base64
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest
from fastapi import FastAPI, HTTPException, Request

from agent_platform.adapters.speech.service import MAX_AUDIO_BYTES, LocalSpeechWorker, SpeechError
from agent_platform.host.api.auth import AuthenticatedPrincipal, SessionStore
from agent_platform.host.api.speech import _connected, speech_router


class FakeSpeech:
    configured = True

    def __init__(self):
        self.calls = []

    async def transcribe(self, audio):
        self.calls.append(("transcribe", audio))
        return "Add a task to exercise."

    async def synthesize(self, text):
        self.calls.append(("synthesize", text))
        return b"RIFF" + b"0" * 40

    async def close(self):
        pass


def test_speech_endpoints_auth_limits_and_explicit_playback():
    backend = FakeSpeech()
    sessions = SessionStore(
        access_tokens={"test-access": AuthenticatedPrincipal("t", "u", "u", "a", "s")}
    )
    app = FastAPI()
    app.include_router(speech_router(backend, sessions, frozenset({"http://testserver"})))

    async def exercise():
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            headers = {"Content-Type": "audio/webm", "Origin": "http://testserver"}
            assert (
                await client.post("/api/speech/transcribe", headers=headers, content=b"audio")
            ).status_code == 401
            headers["Authorization"] = "Bearer test-access"
            assert (
                await client.post(
                    "/api/speech/transcribe",
                    headers={**headers, "Origin": "https://evil.example"},
                    content=b"audio",
                )
            ).status_code == 403
            assert (
                await client.post(
                    "/api/speech/transcribe",
                    headers={**headers, "Content-Type": "text/plain"},
                    content=b"audio",
                )
            ).status_code == 415
            assert (
                await client.post(
                    "/api/speech/transcribe", headers=headers, content=b"x" * (MAX_AUDIO_BYTES + 1)
                )
            ).status_code == 413
            assert (
                await client.post("/api/speech/transcribe", headers=headers, content=b"")
            ).status_code == 400
            assert not backend.calls
            result = await client.post(
                "/api/speech/transcribe", headers=headers, content=b"recording"
            )
            assert result.json() == {"text": "Add a task to exercise.", "language": "en"}
            # STT only returns text; it does not invoke tasks or generate TTS automatically.
            assert backend.calls == [("transcribe", b"recording")]
            json_headers = {**headers, "Content-Type": "application/json"}
            assert (
                await client.post(
                    "/api/speech/playback", headers=json_headers, json={"text": "x" * 2001}
                )
            ).status_code == 400
            spoken = await client.post(
                "/api/speech/playback", headers=json_headers, json={"text": "Your task is saved."}
            )
            assert spoken.status_code == 200
            assert spoken.headers["content-type"] == "audio/wav"
            assert spoken.headers["cache-control"] == "no-store"
            assert backend.calls[-1] == ("synthesize", "Your task is saved.")

    asyncio.run(exercise())


def test_disconnected_browser_cancels_speech_work():
    async def exercise():
        cancelled = asyncio.Event()

        async def receive():
            return {"type": "http.disconnect"}

        async def work():
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        request = Request({"type": "http", "method": "POST", "path": "/"}, receive=receive)
        with pytest.raises(HTTPException) as error:
            await _connected(request, work())
        assert error.value.status_code == 499
        assert cancelled.is_set()

    asyncio.run(exercise())


def test_worker_reuses_models_and_kills_on_cancellation(tmp_path, monkeypatch):
    cache = tmp_path / "models"
    cache.mkdir()
    (cache / "ready.json").write_text("{}")
    processes = []
    packet = {}
    block = asyncio.Event()

    class FakeProcess:
        returncode = None
        killed = False

        def __init__(self):
            self.stdin = SimpleNamespace(write=self.write, drain=self.drain)
            self.stdout = SimpleNamespace(readline=self.readline)
            self.should_block = False

        def write(self, raw):
            packet.update(json.loads(raw))

        async def drain(self):
            pass

        async def readline(self):
            if self.should_block:
                await block.wait()
            return json.dumps({"id": packet["id"], "ok": True, "text": "hello"}).encode() + b"\n"

        def kill(self):
            self.killed = True
            self.returncode = -9

        async def wait(self):
            return self.returncode

    async def spawn(*args, **kwargs):
        assert kwargs["env"]["HF_HUB_OFFLINE"] == "1"
        assert "GOOGLE_API_KEY" not in kwargs["env"]
        process = FakeProcess()
        processes.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setenv("GOOGLE_API_KEY", "synthetic-key-not-for-speech")

    async def exercise():
        worker = LocalSpeechWorker(__import__("pathlib").Path(sys.executable), cache)
        assert await worker.transcribe(b"audio") == "hello"
        assert await worker.transcribe(b"audio") == "hello"
        assert len(processes) == 1
        processes[0].should_block = True
        job = asyncio.create_task(worker.transcribe(b"audio"))
        await asyncio.sleep(0)
        with pytest.raises(SpeechError, match="busy"):
            await worker.transcribe(b"second recording")
        job.cancel()
        with pytest.raises(asyncio.CancelledError):
            await job
        assert processes[0].killed
        assert await worker.transcribe(b"fresh recording") == "hello"
        assert len(processes) == 2
        await worker.close()
        assert processes[1].killed

    asyncio.run(exercise())


def test_unconfigured_speech_never_downloads_models(tmp_path):
    async def exercise():
        worker = LocalSpeechWorker(tmp_path / "missing-python", tmp_path / "models")
        assert not worker.configured
        with pytest.raises(SpeechError, match="not ready"):
            await worker.transcribe(b"recording")
        assert not (tmp_path / "models").exists()
        await worker.close()

    asyncio.run(exercise())


def test_decoder_rejects_corrupt_and_overlong_audio_without_loading_a_model(tmp_path, monkeypatch):
    pytest.importorskip("av")
    pytest.importorskip("numpy")
    import io
    import wave

    from agent_platform.adapters.speech import worker as module

    (tmp_path / "ready.json").write_text('{"stt":"not-used"}')
    original_import = module.import_module

    def optional_module(name):
        if name == "faster_whisper":

            def fail_if_loaded(*args, **kwargs):
                pytest.fail("Invalid audio must be rejected before loading Whisper")

            return SimpleNamespace(WhisperModel=fail_if_loaded)
        return original_import(name)

    monkeypatch.setattr(module, "import_module", optional_module)
    models = module.Models(tmp_path)
    with pytest.raises(module.SpeechInputError, match="could not be decoded"):
        models.transcribe(base64.b64encode(b"corrupt recording").decode())
    wav = io.BytesIO()
    with wave.open(wav, "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16000)
        output.writeframes(b"\0\0" * 16000 * 61)
    with pytest.raises(module.SpeechInputError, match="60 seconds"):
        models.transcribe(base64.b64encode(wav.getvalue()).decode())


def test_worker_timeout_discards_process_before_retry(tmp_path, monkeypatch):
    cache = tmp_path / "models"
    cache.mkdir()
    (cache / "ready.json").write_text("{}")
    killed = []

    async def drain():
        pass

    async def readline():
        await asyncio.Event().wait()

    async def wait():
        return -9

    process = SimpleNamespace(
        returncode=None,
        kill=lambda: killed.append(True),
        wait=wait,
        stdin=SimpleNamespace(write=lambda value: None, drain=drain),
        stdout=SimpleNamespace(readline=readline),
    )

    async def spawn(*args, **kwargs):
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)

    async def exercise():
        worker = LocalSpeechWorker(Path(sys.executable), cache, timeout=0.01)
        with pytest.raises(SpeechError, match="timed out"):
            await worker.transcribe(b"audio")
        assert killed == [True]
        assert worker._process is None
        await worker.close()

    asyncio.run(exercise())
