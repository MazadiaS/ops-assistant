import type { ShownState } from "@/lib/voice";

/**
 * The line between a person (on the left) and the assistant (on the right).
 *
 *   idle       a plain wire
 *   hearing    what the microphone hears leaves on the left and runs to the right
 *   working    dashes run to the right: the request is on its way
 *   speaking   the voice of the assistant comes from the right
 *   waiting    an open switch: nothing runs until the person decides
 */
export type SignalState = "idle" | "listening" | "hearing" | "working" | "speaking" | "waiting";

/** The same for a conversation by voice, whose states are more precise. */
export const SIGNAL_OF: Record<ShownState, SignalState> = {
  connecting: "idle",
  idle: "idle",
  listening: "listening",
  hearing: "hearing",
  transcribing: "working",
  thinking: "working",
  working: "working",
  speaking: "speaking",
  awaiting_approval: "waiting",
};

/** Pixels from one sample to the next, and samples per second. Together: how fast the signal runs. */
const STEP = 5;
const RATE = 55;
const DASH = [9, 7];
const DASH_SPEED = 70;

type Colors = { wire: string; live: string; voice: string; wait: string };

export class SignalPainter {
  private samples: number[] = [];
  private tick = 0;
  private carry = 0;
  private last = 0;
  private offset = 0;
  /** Where the last voice was going. What is left of it runs out in the same direction. */
  private towards: "left" | "right" = "right";
  /** 1: the switch is open. It moves when that changes. */
  private lever = 0;

  constructor(private context: CanvasRenderingContext2D) {}

  /** @param level How loud it is right now, from 0 to 1. */
  paint(state: SignalState, level: number, colors: Colors, now: number, isStill: boolean) {
    const { canvas } = this.context;
    const ratio = window.devicePixelRatio || 1;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    const seconds = Math.min(0.1, (now - this.last) / 1000);
    this.last = now;

    const pen = this.context;
    pen.setTransform(ratio, 0, 0, ratio, 0, 0);
    pen.clearRect(0, 0, width, height);
    const middle = height / 2;
    const end = Math.max(3, Math.min(5, height / 14));
    const [left, right] = [end + 1, width - end - 1];

    const count = Math.max(2, Math.ceil((right - left) / STEP) + 1);
    this.advance(state, level, count, isStill ? 0 : seconds);
    const isOpen = state === "waiting" ? 1 : 0;
    this.lever = isStill ? isOpen : this.lever + (isOpen - this.lever) * Math.min(1, seconds * 14);

    const runs = state === "hearing" || state === "listening";
    if (runs || state === "speaking") this.turn(state === "speaking" ? "left" : "right");
    const color = runs
      ? colors.live
      : state === "speaking" || state === "working"
        ? colors.voice
        : colors.wire;
    pen.strokeStyle = color;
    pen.lineWidth = Math.max(1.5, height / 60);
    pen.lineJoin = "round";
    pen.lineCap = "round";

    if (this.lever > 0.02) {
      this.paintSwitch(left, right, middle, colors);
    } else if (state === "working") {
      this.offset = (this.offset + seconds * DASH_SPEED) % (DASH[0]! + DASH[1]!);
      pen.setLineDash(DASH);
      pen.lineDashOffset = isStill ? 0 : -this.offset;
      this.line(left, middle, right, middle);
      pen.setLineDash([]);
    } else {
      this.paintWave(left, right, middle, middle - end);
    }
    pen.fillStyle = runs ? colors.live : colors.wire;
    this.dot(left, middle, end);
    pen.fillStyle = state === "speaking" || state === "working" ? colors.voice : colors.wire;
    this.dot(right, middle, end);
  }

  /** The other one speaks now. The rest of the voice before it must not turn around. */
  private turn(towards: "left" | "right") {
    if (this.towards !== towards) this.samples.fill(0);
    this.towards = towards;
  }

  /** New samples enter at one end, and all of them move on. */
  private advance(state: SignalState, level: number, count: number, seconds: number) {
    while (this.samples.length < count) this.samples.push(0);
    this.samples.length = count;
    this.carry += seconds * RATE;
    for (; this.carry >= 1; this.carry--) {
      const loud = state === "hearing" || state === "listening" || state === "speaking" ? level : 0;
      // Every second sample points down. Drawn as a curve, that is a wave.
      const sign = this.tick++ % 2 ? -1 : 1;
      this.samples.pop();
      this.samples.unshift(sign * Math.min(1, loud));
    }
  }

  private paintWave(left: number, right: number, middle: number, reach: number) {
    const pen = this.context;
    const { towards } = this;
    const at = (index: number) => (towards === "right" ? left + index * STEP : right - index * STEP);
    const last = this.samples.length - 1;
    pen.beginPath();
    pen.moveTo(at(0), middle);
    for (let index = 1; index < last; index++) {
      const x = Math.min(right, Math.max(left, at(index)));
      // The wire is held at both ends.
      const held = Math.min(1, index / 4, (last - index) / 4);
      const y = middle + this.samples[index]! * held * reach;
      const next = Math.min(right, Math.max(left, at(index + 1)));
      const nextHeld = Math.min(1, (index + 1) / 4, (last - index - 1) / 4);
      const nextY = middle + this.samples[index + 1]! * nextHeld * reach;
      pen.quadraticCurveTo(x, y, (x + next) / 2, (y + nextY) / 2);
    }
    pen.lineTo(towards === "right" ? right : left, middle);
    pen.stroke();
  }

  private paintSwitch(left: number, right: number, middle: number, colors: Colors) {
    const pen = this.context;
    const gap = Math.min(Math.max(44, middle * 1.5), (right - left) / 4);
    const center = (left + right) / 2;
    const [from, to] = [center - gap / 2, center + gap / 2];
    pen.strokeStyle = colors.wire;
    this.line(left, middle, from, middle);
    this.line(to, middle, right, middle);
    pen.strokeStyle = colors.wait;
    pen.lineWidth *= 1.6;
    const angle = -this.lever * 0.5;
    const reach = Math.min(gap, (middle - 2) / Math.max(0.05, Math.sin(-angle)));
    this.line(from, middle, from + Math.cos(angle) * reach, middle + Math.sin(angle) * reach);
    pen.fillStyle = colors.wait;
    this.dot(from, middle, 3.5);
    this.dot(to, middle, 3.5);
  }

  private line(fromX: number, fromY: number, toX: number, toY: number) {
    this.context.beginPath();
    this.context.moveTo(fromX, fromY);
    this.context.lineTo(toX, toY);
    this.context.stroke();
  }

  private dot(x: number, y: number, radius: number) {
    this.context.beginPath();
    this.context.arc(x, y, radius, 0, Math.PI * 2);
    this.context.fill();
  }
}
