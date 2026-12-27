"use client";

import { useReducedMotion } from "motion/react";
import DitherReveal from "./dither-reveal";

/** Two hands in soft peach dots, the bottom layer of a page: everything else sits on top. */
export function HandsBackdrop({ faint }: { faint?: boolean }) {
  const still = useReducedMotion();
  return (
    <div aria-hidden className={`pointer-events-none fixed inset-0 z-0 overflow-hidden bg-white ${faint ? "opacity-40" : ""}`}>
      {/* On a tall screen the picture is turned on its side, so the hands fill it from top and bottom. */}
      <div className="absolute top-1/2 left-1/2 aspect-2/1 w-full -translate-x-1/2 -translate-y-1/2 overflow-hidden bg-white portrait:w-[max(100lvh,200vw)] portrait:rotate-90">
        <DitherReveal image="/hands.jpg" wave={!still} waveSpeed={45} />
        {/* Screen blend turns the black dots into the landing page's sunset colours. */}
        <div className="absolute inset-0 bg-linear-to-r from-[#fbc4b2] to-[#f3c3d4] mix-blend-screen" />
        {/* Hides the hairline the canvas leaves along its top and bottom edges on small screens. */}
        <div className="absolute inset-x-0 top-0 h-0.5 bg-white" />
        <div className="absolute inset-x-0 bottom-0 h-0.5 bg-white" />
      </div>
    </div>
  );
}
