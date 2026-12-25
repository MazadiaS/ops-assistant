"use client";

import { useTheme } from "next-themes";
import { useEffect, useRef } from "react";

import { useCalm } from "@/lib/motion";
import { SignalPainter, type SignalState } from "@/lib/signal";
import { cn } from "@/lib/utils";

/** For how long the last wave may run out after something has ended. */
const RUN_OUT_MS = 4_000;

/** The line between the person and the assistant, see lib/signal.ts. What it shows also stands next to it in words. */
export function SignalLine({
  state,
  level,
  className,
}: {
  state: SignalState;
  /** How loud it is right now, from 0 to 1. */
  level?: () => number;
  className?: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const painter = useRef<SignalPainter>(null);
  const isStill = useCalm();
  const { resolvedTheme } = useTheme();

  useEffect(() => {
    const element = canvas.current;
    const context = element?.getContext("2d");
    if (!element || !context) return;
    painter.current ??= new SignalPainter(context);
    const styles = getComputedStyle(element);
    const color = (name: string) => styles.getPropertyValue(name);
    const colors = {
      wire: color("--input"),
      live: color("--live"),
      voice: color("--ring"),
      wait: color("--wait"),
    };

    let frame = 0;
    const began = performance.now();
    const draw = (now: number) => {
      painter.current!.paint(state, level?.() ?? 0, colors, now, isStill);
      // A plain wire does not move. There is no reason to draw it sixty times a second.
      const isMoving = !isStill && (state !== "idle" || now - began < RUN_OUT_MS);
      if (isMoving) frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(draw);
    });
    observer.observe(element);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [isStill, level, resolvedTheme, state]);

  return <canvas ref={canvas} aria-hidden className={cn("block h-6 w-full", className)} />;
}
