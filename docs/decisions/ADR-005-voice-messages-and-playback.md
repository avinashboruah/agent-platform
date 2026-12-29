# ADR-005 — Voice messages and optional local playback

| Field | Value |
| --- | --- |
| Status | Accepted by the project owner on 2026-12-27 |
| Related work | Voice delivery in #84; supplements [ADR-001](ADR-001-runtime-and-speech.md) |

## Context

Users need both short, controlled voice messages and an interruptible live conversation. A recording must not create a separate agent workflow or silently turn a preview into an executed action. Normal app startup should not download speech models or import inference frameworks.

## Decision

Keep native speech-to-speech calls through LiveKit. Add a separate microphone button for voice messages: record, press Send to stop and submit, or Stop & review to edit the transcript first. Cancel discards the pending recording/transcription. Recording stops automatically before the one-minute limit and never auto-sends. Typing remains available. Live calls and voice-message recording cannot use the microphone simultaneously.

Use faster-whisper's multilingual `small` model on CPU with INT8, with English explicitly selected for this first implementation. Use Kokoro-82M with the American English `af_heart` voice for optional playback. Listen is explicit per assistant reply; speech is never generated automatically. Stop, changing modes or leaving Chat releases playback resources.

Speech providers sit behind `SpeechBackend`. A persistent private subprocess lazily loads models and processes one job at a time. Completed model objects can serve later jobs; conversation history and task execution never live in that process. The main app stays on Python 3.14. Kokoro 0.9.4 declares Python below 3.14, so inference uses an isolated Python 3.12 uv project in `tools/speech-worker`. CPU PyTorch comes from its CPU wheel index. This is an additional input/output adapter, not a second orchestration framework.

The explicit `prepare` command downloads inference weights, the chosen voice and pronunciation resources into a local cache and records resolved snapshot paths. It marks the cache ready only after both engines load and pass a synthetic speech round trip. Serving sets offline flags and loads those paths; it does not silently download missing models. Model upgrades require another explicit preparation and verification. Keep inference dependencies and model assets out of the main application environment and Git.

`POST /api/speech/transcribe` accepts an authenticated recording and returns text only. The frontend passes that transcript into the same Preview/Execute request path as typed text. `POST /api/speech/playback` accepts authenticated text and returns WAV audio. Neither endpoint can invoke agent tools. Speech mode never overrides permissions or claims that a task is saved without the normal host result.

## Boundaries and limits

- Check authentication and Origin before processing media. Reject unsupported content types, empty uploads and uploads over 5 MB. Decode incrementally and reject audio longer than 60 seconds.
- Limit playback input to 2000 characters and output to 120 seconds. Do not silently truncate recordings or replies.
- Keep recordings, generated speech and worker diagnostics out of persistent storage and access logs. The submitted transcript then follows the existing chat/model privacy policy. Audio responses use `Cache-Control: no-store`.
- Use fixed worker commands and host-controlled model paths. The subprocess receives no account credentials or provider API keys. It has no task tools. The process boundary is not an OS sandbox.
- Reject concurrent inference instead of retaining an unbounded queue of recordings. Bound jobs to 120 seconds; cancellation, timeout or protocol failure kills the worker before another job can use it. Host shutdown closes the worker.
- Dispose browser microphone tracks, fetches, audio players and Blob URLs on cancel, completion and navigation. A cancelled recording must not submit a later transcription response.
- Local inference remains optional: absent dependencies or model cache disable microphone/Listen controls with setup hints. Text chat and live calls remain independently usable.

## Evidence and remaining checks

Speaches is a source reference for improving our existing worker. The owner
clarified that it must not become a runtime service dependency. The experimental
HTTP adapter, provider factory and deployment configuration were removed.
Potential improvements remain proposals in the [research notes](../08-engineering/speaches-reuse.md);
no switch to ONNX or new model lifecycle policy is accepted by this review.

Offline tests cover API authorization and limits, transcription without automatic actions/TTS, corrupt and overlong audio, request cancellation, process reuse, timeout cleanup and disabled configuration. Frontend type/build checks cover integration. Python 3.12 grammar is checked independently of the main interpreter.

This session could not install the worker: the Python download failed because DNS/network access was unavailable. `espeak-ng` is also absent. Therefore dependency resolution, the separate worker lockfile, actual model loading, English transcription quality, playback quality, latency and RAM use remain unverified. Do not treat fake-provider tests as live inference evidence. Complete [local speech setup](../08-engineering/development.md#local-voice-messages-and-optional-playback), then record a real benchmark before release.

Future multilingual or mixed-language support requires language routing and recording tests; multilingual weights alone do not establish usable mixed-language transcription or speech output.

References: [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Kokoro package requirements](https://github.com/hexgrad/kokoro/blob/main/pyproject.toml), [Kokoro voices](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md).
