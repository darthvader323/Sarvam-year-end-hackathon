"use client";

import { MotionConfig } from "motion/react";

/** Follow the visitor's reduced-motion setting everywhere. */
export function Motion({ children }: { children: React.ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>;
}
