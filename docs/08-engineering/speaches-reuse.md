# Speaches reference: lessons for our own speech worker

Reviewed local source: `reference/speaches`, commit
`993994f7984bf3fe9655b267448328cf66fccb42`.
Upstream: [speaches-ai/speaches](https://github.com/speaches-ai/speaches/tree/993994f7984bf3fe9655b267448328cf66fccb42).

## Scope and current state

Study useful logic and architecture, then apply justified improvements inside
our own speech implementation. Speaches stays in the ignored reference folder.
It is not imported, called as a service or required to run Agent Platform.

The experimental HTTP adapter, backend-selection factory, service deployment
files and their tests have been removed after the owner clarified this scope.
The host again constructs `LocalSpeechWorker` directly. Our existing
`SpeechBackend` interface, isolated inference process, faster-whisper small,
PyTorch Kokoro and LiveKit calls retain their current behavior.

Everything below is a candidate improvement, not a completed implementation or
an accepted change of inference engine.

## Useful patterns to study

Paths below are relative to the reviewed Speaches checkout.

| Pattern | Source | Possible use in our own code |
| --- | --- | --- |
| Lazy model loading and idle unloading | `src/speaches/executors/shared/base_model_manager.py` | Study reference counting, locks and idle timers. Our worker already loads lazily and reuses models; measure idle RAM before adding an unload policy. Keep cancellation from racing with unloading. |
| Whisper configuration | `src/speaches/executors/whisper.py` | Compare CPU/INT8 configuration and model-file validation with our existing faster-whisper worker. Retain our bounded decoding and fixed model choice. |
| ONNX Kokoro | `src/speaches/executors/kokoro.py` | Evaluate ONNX as an alternative to our PyTorch Kokoro implementation. It needs different model files and an actual latency/RAM/quality comparison before adoption. |
| Explicit cache preparation | Executor registries and `src/speaches/hf_utils.py` | Compare model download, inventory and file validation with our existing prepare command. Preserve offline serving, recorded revisions and a synthetic readiness check. Model cards are needed for upstream discovery, not necessarily for ours. |
| Streaming WAV handling | `src/speaches/routers/speech.py` | If we later stream WAV output, account for unknown header lengths and bound actual decoded samples. Do not relax our current output limits. |
| Separation of responsibilities | Executors, routers and configuration modules | Keep transport, model loading, decoding and inference separate where this reduces coupling. Retain our existing host/worker boundary instead of recreating upstream layers. |
| Configuration and packaging | `src/speaches/config.py`, `Dockerfile`, Compose files | Learn from explicit device/thread settings and separate inference dependencies. Any future container should package our worker and preserve its cancellation behavior. |

## Boundaries we keep

- The host owns account authentication, permissions, task execution, memory and
  agent workflows. Speech converts audio/text; it has no task tools.
- LiveKit owns live calls. The microphone sends an ordinary voice message;
  Listen generates playback only when clicked.
- The main application remains independent of inference libraries. Our worker
  uses its own Python environment and locally prepared model cache.
- Keep upload, decoded-duration, output-size, timeout and concurrency limits.
  Cancel or timeout kills the worker before reuse. Validate changes against
  these guarantees rather than assuming upstream behavior is equivalent.
- Do not adopt upstream chat/realtime endpoints, Gradio UI, extra models,
  diarization or model-management APIs merely because they exist.

## Caveats from the review

Upstream offers optional service authentication, broad example port bindings
and a larger dependency set than our use case needs. These are reasons to
review individual patterns instead of importing the whole project. Idle model
unloading is not proof that audio memory has been erased. A process healthcheck
is not evidence that models can load or produce useful speech.

No real Speaches inference benchmark was completed. Docker daemon access was
unavailable. The removed HTTP-adapter tests established only that adapter's
behavior; they are not evidence for future changes to our own worker.

## Next implementation approach

Choose one observed problem in our worker, compare the relevant upstream
pattern, and make the smallest change that solves it. Add focused regression
checks and compare the same synthetic input before and after. Keep uncertain
choices, particularly ONNX and idle unloading, open until measurements support
them. Do not introduce a Speaches service as part of that work.

## License and provenance

Speaches is MIT-licensed, copyright 2024 Fedir Zadniprovskyi. These notes describe
patterns; no upstream Python implementation is vendored into our application.
If a future change copies substantial source, preserve the upstream copyright
and MIT permission notice. Model weights and voices have separate licenses.
