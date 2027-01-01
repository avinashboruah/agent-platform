import { useEffect, useRef, useState } from "react";
import { api } from "../api";

export function useVoiceMessage(onTranscript: (text: string, submit: boolean) => Promise<void>) {
  const [state, setState] = useState<"idle" | "starting" | "recording" | "transcribing">("idle");
  const [error, setError] = useState<string | null>(null);
  const [level, setLevel] = useState(0);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const audioCtx = useRef<AudioContext | null>(null);
  const rafId = useRef<number | null>(null);
  const elapsedTimer = useRef<ReturnType<typeof setInterval> | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const mounted = useRef(true);
  const busy = useRef(false);
  const callback = useRef(onTranscript);
  callback.current = onTranscript;
  const submitOnStop = useRef(false);

  function releaseMicrophone() {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    if (elapsedTimer.current) clearInterval(elapsedTimer.current);
    elapsedTimer.current = null;
    if (rafId.current !== null) cancelAnimationFrame(rafId.current);
    rafId.current = null;
    if (audioCtx.current) {
      void audioCtx.current.close().catch(() => {});
      audioCtx.current = null;
    }
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
    if (mounted.current) {
      setLevel(0);
      setElapsedSeconds(0);
    }
  }

  function startLevelMeter(media: MediaStream) {
    if (typeof AudioContext === "undefined") return;
    try {
      const ctx = new AudioContext();
      const source = ctx.createMediaStreamSource(media);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      audioCtx.current = ctx;
      const samples = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        if (!mounted.current || audioCtx.current !== ctx) return;
        analyser.getByteTimeDomainData(samples);
        let sumSq = 0;
        for (let i = 0; i < samples.length; i++) {
          const norm = (samples[i] - 128) / 128;
          sumSq += norm * norm;
        }
        const rms = Math.sqrt(sumSq / samples.length);
        setLevel(Math.min(1, rms * 4.5));
        rafId.current = requestAnimationFrame(tick);
      };
      rafId.current = requestAnimationFrame(tick);
    } catch {
      // Level meter is decorative feedback; recording still works without it.
    }
  }

  function cancel() {
    generation.current++;
    controller.current?.abort();
    controller.current = null;
    const current = recorder.current;
    recorder.current = null;
    if (current && current.state !== "inactive") current.stop();
    releaseMicrophone();
    busy.current = false;
    if (mounted.current) setState("idle");
  }

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      cancel();
    };
  }, []);

  function stop(submit: boolean) {
    submitOnStop.current = submit;
    const current = recorder.current;
    if (current?.state === "recording") {
      setState("transcribing");
      current.stop();
      releaseMicrophone();
    }
  }

  async function start() {
    if (busy.current) return;
    busy.current = true;
    const attempt = ++generation.current;
    setError(null);
    setState("starting");
    try {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
        throw new Error(
          "Voice recording is unavailable. Use HTTPS or localhost, or type your message.",
        );
      }
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current || attempt !== generation.current) {
        media.getTracks().forEach((track) => track.stop());
        return;
      }
      stream.current = media;
      const mimeType = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find(
        (type) => MediaRecorder.isTypeSupported(type),
      );
      if (!mimeType) throw new Error("This browser cannot record a supported audio format.");
      const current = new MediaRecorder(media, { mimeType, audioBitsPerSecond: 64000 });
      recorder.current = current;
      const chunks: Blob[] = [];
      let bytes = 0;
      current.ondataavailable = (event) => {
        if (attempt !== generation.current) return;
        bytes += event.data.size;
        if (bytes > 5 * 1024 * 1024) {
          cancel();
          setError("Recording exceeded 5 MB. Try a shorter message.");
          return;
        }
        if (event.data.size) chunks.push(event.data);
      };
      current.onerror = () => {
        if (attempt !== generation.current) return;
        cancel();
        setError("Microphone recording failed. Try again.");
      };
      current.onstop = () => {
        if (!mounted.current || attempt !== generation.current) return;
        releaseMicrophone();
        recorder.current = null;
        const audio = new Blob(chunks, { type: current.mimeType });
        const submit = submitOnStop.current;
        const abort = new AbortController();
        controller.current = abort;
        setState("transcribing");
        void (async () => {
          try {
            const result = await api.transcribeVoice(audio, abort.signal);
            if (!mounted.current || attempt !== generation.current) return;
            busy.current = false;
            controller.current = null;
            setState("idle");
            await callback.current(result.text, submit);
          } catch (err) {
            if (mounted.current && attempt === generation.current) {
              setError(err instanceof Error ? err.message : "Transcription failed. Try again.");
            }
          } finally {
            if (mounted.current && attempt === generation.current) {
              busy.current = false;
              controller.current = null;
              setState("idle");
            }
          }
        })();
      };
      submitOnStop.current = false;
      current.start(250);
      setElapsedSeconds(0);
      startLevelMeter(media);
      elapsedTimer.current = setInterval(() => {
        if (mounted.current && attempt === generation.current) {
          setElapsedSeconds((s) => Math.min(60, s + 1));
        }
      }, 1000);
      setState("recording");
      timer.current = setTimeout(() => stop(false), 59000);
    } catch (err) {
      if (mounted.current && attempt === generation.current) {
        cancel();
        setError(err instanceof Error ? err.message : "Could not access the microphone.");
      }
    }
  }

  return { state, error, level, elapsedSeconds, start, stop, cancel };
}
