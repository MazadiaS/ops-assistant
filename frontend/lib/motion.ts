import { useReducedMotionConfig, type Transition } from "framer-motion";

/** Small things under the finger: quick, with a hint of overshoot. */
export const SNAPPY: Transition = { type: "spring", stiffness: 520, damping: 34, mass: 0.8 };

/** Panels and content that comes into view. */
export const SMOOTH: Transition = { type: "spring", stiffness: 260, damping: 30 };

export const NONE: Transition = { duration: 0 };

/**
 * True when movement should be left out: because the system asks for it, or
 * because the person switched it off in the settings.
 */
export function useCalm(): boolean {
  return useReducedMotionConfig() ?? false;
}
