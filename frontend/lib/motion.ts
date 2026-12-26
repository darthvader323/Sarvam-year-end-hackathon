"use client";

import { useReducedMotion } from "motion/react";

/** The few motion values the agent stage reads. */
export const motionSpec = {
  spring: { micro: { visualDuration: 0.2 }, base: { visualDuration: 0.3 }, emphasis: { visualDuration: 0.4 } },
};

export function useMotion() {
  return { reduce: useReducedMotion() ?? false, scale: 1 };
}
