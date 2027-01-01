import { useEffect, useRef } from "react";
import type {
  AvatarDefinition,
  AvatarMood,
  AvatarState,
  AvatarStateDefinition,
} from "open-bot-avatar";
import { mountAvatar, type MountedAvatar } from "open-bot-avatar/dom";
import "./LifeAgentAvatar.css";

interface LifeAgentAvatarProps {
  definition: AvatarDefinition;
  state?: AvatarState | AvatarStateDefinition;
  mood?: AvatarMood;
  size?: number;
  color?: string;
  eyeColor?: string;
  followPointer?: boolean;
  className?: string;
}

export function LifeAgentAvatar({
  definition,
  state = "idle",
  mood = "neutral",
  size = 44,
  color = "var(--accent)",
  eyeColor = "#1a1620",
  followPointer = true,
  className = "",
}: LifeAgentAvatarProps) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const avatarRef = useRef<MountedAvatar | null>(null);
  const isSleepy = typeof state !== "string" && state.id === "sleepy";

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const mounted = mountAvatar(host, {
      definition,
      color,
      eyeColor,
      depth: 6,
      state,
      mood,
      followPointer,
      reducedMotion: "system",
      label: definition.name,
    });
    avatarRef.current = mounted;
    return () => {
      mounted.destroy();
      avatarRef.current = null;
    };
  }, [definition]);

  useEffect(() => {
    avatarRef.current?.update({
      color,
      eyeColor,
      state,
      mood,
      followPointer,
    });
  }, [color, eyeColor, state, mood, followPointer]);

  return (
    <div
      style={{ width: size, height: size }}
      className={`life-agent-avatar shrink-0 ${className}`}
    >
      <div ref={hostRef} style={{ width: size, height: size }} />
      {isSleepy && (
        <span
          className={`life-agent-avatar__zzz ${size >= 140 ? "life-agent-avatar__zzz--lg" : ""}`}
          aria-hidden="true"
        >
          <span className="life-agent-avatar__z life-agent-avatar__z--1">z</span>
          <span className="life-agent-avatar__z life-agent-avatar__z--2">Z</span>
          <span className="life-agent-avatar__z life-agent-avatar__z--3">Z</span>
        </span>
      )}
    </div>
  );
}
