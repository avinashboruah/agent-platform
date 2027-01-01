import { useCallback, useEffect, useRef, useState } from "react";
import { Room, RoomEvent, Track } from "livekit-client";
import { api } from "../api";

export type VoiceCallState = "idle" | "consent" | "connecting" | "waiting_agent" | "live";

/**
 * Manages the LiveKit live voice call above the desktop/mobile shell boundary
 * so rotating a phone/tablet or resizing the window never drops an active call.
 */
export function useVoiceCall(onBeforeStart?: () => void) {
  const [voiceState, setVoiceState] = useState<VoiceCallState>("idle");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const roomRef = useRef<Room | null>(null);
  const callGeneration = useRef(0);
  const audioHostRef = useRef<HTMLDivElement | null>(null);
  const beforeStartRef = useRef(onBeforeStart);
  beforeStartRef.current = onBeforeStart;

  const clearAudioHost = useCallback(() => {
    if (audioHostRef.current) {
      audioHostRef.current.innerHTML = "";
    }
  }, []);

  const endVoiceCall = useCallback(async () => {
    callGeneration.current++;
    const room = roomRef.current;
    if (room) {
      try {
        const payload = new TextEncoder().encode(JSON.stringify({ type: "session.close" }));
        await room.localParticipant.publishData(payload, { reliable: true });
      } catch {
        // Disconnect cleanly even if data channel already closed.
      }
      await room.disconnect();
      roomRef.current = null;
    }
    clearAudioHost();
    setVoiceState("idle");
  }, [clearAudioHost]);

  const requestConsent = useCallback(() => {
    setVoiceError(null);
    setVoiceState("consent");
  }, []);

  const cancelConsent = useCallback(() => {
    setVoiceState("idle");
  }, []);

  const startVoiceCall = useCallback(async () => {
    const attempt = ++callGeneration.current;
    beforeStartRef.current?.();
    setVoiceError(null);
    setVoiceState("connecting");
    try {
      const bundle = await api.getVoiceToken(true);
      if (attempt !== callGeneration.current) return;
      const room = new Room();
      roomRef.current = room;
      room.on(RoomEvent.ParticipantConnected, () => {
        setVoiceState("live");
      });
      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio && audioHostRef.current) {
          const el = track.attach();
          audioHostRef.current.appendChild(el);
          setVoiceState("live");
        }
      });
      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        track.detach().forEach((el) => el.remove());
      });
      room.on(RoomEvent.Disconnected, () => {
        if (roomRef.current !== room) return;
        clearAudioHost();
        roomRef.current = null;
        setVoiceState("idle");
      });
      await room.connect(bundle.url, bundle.token);
      if (attempt !== callGeneration.current) {
        await room.disconnect();
        return;
      }
      await room.localParticipant.setMicrophoneEnabled(true);
      if (attempt !== callGeneration.current) {
        await room.disconnect();
        return;
      }
      roomRef.current = room;
      setVoiceState(room.remoteParticipants.size > 0 ? "live" : "waiting_agent");
    } catch (err) {
      if (attempt !== callGeneration.current) return;
      if (roomRef.current) {
        await roomRef.current.disconnect();
        roomRef.current = null;
      }
      setVoiceError(err instanceof Error ? err.message : "Could not start voice call.");
      setVoiceState("idle");
    }
  }, [clearAudioHost]);

  useEffect(() => {
    return () => {
      callGeneration.current++;
      if (roomRef.current) {
        void roomRef.current.disconnect();
        roomRef.current = null;
      }
    };
  }, []);

  return {
    voiceState,
    voiceError,
    audioHostRef,
    requestConsent,
    cancelConsent,
    startVoiceCall,
    endVoiceCall,
  };
}
