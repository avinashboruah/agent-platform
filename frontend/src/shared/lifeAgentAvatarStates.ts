import type { AvatarStateDefinition } from "open-bot-avatar";

/**
 * Custom experimental AvatarStateDefinition poses for the Life Agent Teddy Bear.
 * Each pose is a pure deterministic function of StateContext and respects reducedMotion.
 */

export const LISTENING_STATE: AvatarStateDefinition = {
  id: "listening",
  pose(ctx) {
    const r = ctx.rest(0.85);
    const nod = ctx.wave(1.6) * 0.055 * ctx.live;
    return {
      ...r,
      yaw: r.yaw * 0.4,
      pitch: r.pitch + 0.14 * ctx.live + nod,
      lift: r.lift - 0.8 * ctx.live + ctx.wave(1.6) * 0.7 * ctx.live,
      sx: 1 - 0.015 * ctx.live,
      sy: 1 + 0.03 * ctx.live,
      blink: r.blink * 0.25,
      squintL: 0,
      squintR: 0,
    };
  },
};

export const CURIOUS_STATE: AvatarStateDefinition = {
  id: "curious",
  pose(ctx) {
    const r = ctx.rest(1.0);
    return {
      ...r,
      yaw: r.yaw * 0.4 + 0.12 * ctx.live,
      pitch: r.pitch - 0.05 * ctx.live,
      roll: (11 + ctx.wave(3.4) * 2.2) * ctx.live,
      squintL: 0,
      squintR: 0.18 * ctx.live,
    };
  },
};

export const SPEAKING_STATE: AvatarStateDefinition = {
  id: "speaking",
  pose(ctx) {
    const r = ctx.rest(0.9);
    const talk = Math.abs(ctx.wave(0.62));
    const sway = ctx.wave(1.4);
    return {
      ...r,
      lift: r.lift - talk * 2.5 * ctx.live,
      roll: sway * 4.5 * ctx.live,
      sx: 1 - talk * 0.025 * ctx.live,
      sy: 1 + talk * 0.05 * ctx.live,
      eyes: { arc: 1, slit: 0 },
    };
  },
};

export const SLEEPY_STATE: AvatarStateDefinition = {
  id: "sleepy",
  pose(ctx) {
    const r = ctx.rest(1.75);
    const breath = ctx.wave(3.6);
    return {
      ...r,
      yaw: r.yaw * 0.55,
      pitch: r.pitch + 0.15 * ctx.live,
      roll: (-7.5 + ctx.wave(4.4) * 2.2) * ctx.live,
      lift: r.lift + (1.6 + breath * 0.8) * ctx.live,
      sx: 1 - breath * 0.02 * ctx.live,
      sy: 1 + breath * 0.032 * ctx.live,
      gazeX: r.gazeX * 0.25,
      gazeY: 0.35,
      blink: 1,
      eyes: { arc: 0, slit: 1 },
      squintL: 1,
      squintR: 1,
    };
  },
};

export const GREETING_STATE: AvatarStateDefinition = {
  id: "greeting",
  pose(ctx) {
    const r = ctx.rest(1.0);
    const age = ctx.stateAge ?? 0;
    const active = ctx.live && age < 2.2;
    if (!active) {
      return { ...r, eyes: { arc: 1, slit: 0 } };
    }
    const env = Math.max(0, 1 - age / 2.2);
    const hop = Math.abs(Math.sin(age * Math.PI * 2.4));
    const wiggle = Math.sin(age * Math.PI * 4.8);
    return {
      ...r,
      lift: r.lift - hop * 5.2 * env,
      roll: wiggle * 10 * env,
      yaw: r.yaw + Math.sin(age * Math.PI * 2.4) * 0.2 * env,
      sx: 1 - hop * 0.04 * env,
      sy: 1 + hop * 0.06 * env,
      eyes: { arc: 1, slit: 0 },
    };
  },
};
