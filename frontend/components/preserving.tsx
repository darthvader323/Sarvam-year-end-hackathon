"use client";

import { motion } from "motion/react";
import NeonHelix from "./neon-helix-drift";

/*
 * The helix adds light, so it can only draw on black. It is given the opposite of
 * each colour we want and the layer is then inverted: black turns white and the
 * strands come out in the sunset peach and pink.
 */
const PEACH = "#075971"; // shows as #f8a68e
const PINK = "#175f47"; // shows as #e8a0b8
const SOFT_PEACH = "#043b4d"; // shows as #fbc4b2
const BLUSH = "#041c25"; // shows as #fbe3da

/** Shown while a new person's archive is being created. */
export function Preserving({ name }: { name: string }) {
  return (
    <motion.div role="status" className="fixed inset-0 z-[60] overflow-hidden bg-white" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.5 }}>
      <div aria-hidden className="absolute inset-0 invert">
        <NeonHelix
          background="#000000"
          hotColor={PEACH}
          coolColor={PINK}
          style={{ minWidth: 0, minHeight: 0 }}
          // Dust and hot nodes have built-in colours that would invert to brown and navy.
          advanced={{ cyanColor: SOFT_PEACH, warmColor: PEACH, strandColor: PEACH, haloColor: PINK, hazeColor: BLUSH, haloOpacity: 30, hotGlow: 30, dustCount: 0, nodeShare: 0 }}
        />
      </div>
      {/* The same wash as the hands: keeps crossing points peach and pink instead of hard red. */}
      <div aria-hidden className="pointer-events-none absolute inset-0 bg-linear-to-r from-[#f8a68e] to-[#e8a0b8] opacity-60 mix-blend-screen" />
      <div className="absolute inset-x-0 bottom-[12%] px-4 text-center">
        <p className="mx-auto w-fit rounded-full bg-white/90 px-6 py-3 font-serif text-2xl ring-1 ring-black/10">Preserving {name}&rsquo;s stories…</p>
      </div>
    </motion.div>
  );
}
