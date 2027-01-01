import { useEffect, useRef, useState } from "react";
import { api } from "../api";

export function useSpeechPlayback() {
  const [activeId, setActiveId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const url = useRef<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const mounted = useRef(true);

  function stop() {
    generation.current++;
    controller.current?.abort();
    controller.current = null;
    if (audio.current) {
      audio.current.onended = null;
      audio.current.onerror = null;
      audio.current.pause();
      audio.current.src = "";
      audio.current = null;
    }
    if (url.current) URL.revokeObjectURL(url.current);
    url.current = null;
    if (mounted.current) {
      setActiveId(null);
      setLoading(false);
    }
  }

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      stop();
    };
  }, []);

  async function play(id: string, text: string) {
    const alreadyActive = activeId === id;
    stop();
    setError(null);
    if (alreadyActive) return;
    const attempt = generation.current;
    const abort = new AbortController();
    controller.current = abort;
    setActiveId(id);
    setLoading(true);
    try {
      const blob = await api.playbackSpeech(text, abort.signal);
      if (!mounted.current || attempt !== generation.current) return;
      const objectUrl = URL.createObjectURL(blob);
      url.current = objectUrl;
      const player = new Audio(objectUrl);
      audio.current = player;
      player.onended = () => {
        if (audio.current === player) stop();
      };
      player.onerror = () => {
        if (audio.current !== player || !mounted.current) return;
        stop();
        setError("Audio playback failed. Try again.");
      };
      setLoading(false);
      await player.play();
    } catch (err) {
      if (mounted.current && attempt === generation.current) {
        stop();
        setError(err instanceof Error ? err.message : "Speech playback failed.");
      }
    }
  }

  return { activeId, loading, error, play, stop };
}
