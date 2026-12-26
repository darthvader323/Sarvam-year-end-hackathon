"use client";

import { motion, useScroll, useTransform } from "motion/react";
import { Instrument_Serif } from "next/font/google";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Reveal, Words } from "@/components/ui";
import { supabase } from "@/lib/api";

// The landing page's condensed display face.
const display = Instrument_Serif({ subsets: ["latin"], weight: "400" });

const PILL = "inline-flex items-center justify-center gap-3 rounded-full bg-black font-medium text-white transition duration-200 hover:bg-neutral-800 active:scale-97";

// Loaded only in the browser, so three.js is not part of any other page.
const StillSunsetMeadow = dynamic(() => import("@/components/still-sunset-meadow"), { ssr: false });

// Each heading has a grey middle, like the headline.
const CHAPTERS = [
  { nav: "Stories", title: ["The stories", "they", "told you."], text: "Remember the stories they told you? The ones about their childhood, their struggles, their first achievements, and a world that no longer exists?" },
  { nav: "Voice", title: ["Their voice,", "kept", "as it was."], text: "Their voice carries more than words. It carries emotion, memories, and a part of them that deserves to be preserved." },
  { nav: "Legacy", title: ["A life", "you can", "ask about."], text: "What if future generations could ask questions, discover memories, and hear those stories again?" },
];

const CARD = "rounded-[2rem] bg-white shadow-[0_30px_80px_-30px_rgb(180_90_70/0.35)] ring-1 ring-black/5";

/** Drawn illustrations in the meadow's sunset colours. */
function Art({ index }: { index: number }) {
  if (index === 0)
    return (
      <div className={`${CARD} w-72 -rotate-3 p-3 pb-12`}>
        <svg viewBox="0 0 80 90" role="img" aria-label="Illustration of a grandparent and grandchild" className="w-full rounded-3xl">
          <defs>
            <linearGradient id="dusk" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#f6d5d2" />
              <stop offset="1" stopColor="#f8a68e" />
            </linearGradient>
          </defs>
          <rect width="80" height="90" fill="url(#dusk)" />
          <rect x="6" y="38" width="11" height="11" fill="#fff7e8" />
          <path d="M0 72h16v-5h18v5h20v-8h14v4h12v22H0z" fill="#8aaa18" />
          <g fill="#262626"><circle cx="34" cy="40" r="10" /><path d="M16 90c0-27 8-38 18-38s18 11 18 38z" /><circle cx="59" cy="57" r="7" /><path d="M47 90c0-18 5-25 12-25s13 7 13 25z" /></g>
        </svg>
      </div>
    );
  if (index === 1)
    return (
      <div className={`${CARD} flex w-full max-w-sm flex-col items-center gap-8 p-10`}>
        <div aria-hidden className="flex h-24 items-center gap-1">
          {Array.from({ length: 36 }, (_, i) => (
            <motion.span key={i} className="w-1 rounded-full bg-[#f8a68e]" animate={{ height: [8, 14 + ((i * 29) % 70), 8] }} transition={{ repeat: Infinity, duration: 1.4 + (i % 5) * 0.2, delay: (i % 9) * 0.08 }} />
          ))}
        </div>
        <span aria-hidden className="grid size-16 place-items-center rounded-full bg-black"><span className="size-4 rounded-full bg-[#f8a68e]" /></span>
      </div>
    );
  return (
    <div className={`${CARD} w-full max-w-sm p-6`}>
      <svg viewBox="0 0 320 240" role="img" aria-label="Illustration of memories joining into a timeline" className="w-full">
        <motion.path d="M20 200 C80 200 70 120 130 120 S180 50 240 60 S290 30 305 25" fill="none" stroke="#171717" strokeWidth="1.5" initial={{ pathLength: 0 }} whileInView={{ pathLength: 1 }} viewport={{ once: true }} transition={{ duration: 2.2 }} />
        {([[20, 200, "#f8a68e"], [130, 120, "#e8a0b8"], [240, 60, "#f2c83a"], [305, 25, "#8aaa18"]] as const).map(([x, y, colour], i) => (
          <motion.g key={i} initial={{ opacity: 0, scale: 0.6 }} whileInView={{ opacity: 1, scale: 1 }} viewport={{ once: true }} transition={{ delay: 0.3 + i * 0.5 }}>
            <rect x={x - 7} y={y - 7} width="14" height="14" fill={colour} />
            <rect x={Math.min(x + 10, 268)} y={y + 8} width="46" height="28" rx="6" fill={colour} opacity=".28" />
          </motion.g>
        ))}
      </svg>
    </div>
  );
}

function Chapter({ index }: { index: number }) {
  const ref = useRef<HTMLElement>(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start end", "end start"] });
  const y = useTransform(scrollYProgress, [0, 1], [50, -50]);
  const c = CHAPTERS[index];
  return (
    <section ref={ref} id={`chapter-${index + 1}`} className="mx-auto grid min-h-[70vh] max-w-5xl items-center gap-12 px-6 py-20 md:grid-cols-2">
      <motion.div style={{ y }} className={`flex justify-center ${index % 2 ? "md:order-2" : ""}`}>
        <Art index={index} />
      </motion.div>
      <Reveal>
        <p className="text-xs font-medium uppercase tracking-[0.16em] text-neutral-400">Chapter 0{index + 1}</p>
        <h2 className={`mt-4 text-balance text-5xl leading-[0.95] tracking-tight sm:text-7xl ${display.className}`}>
          {c.title[0]} <span className="text-neutral-500">{c.title[1]}</span> {c.title[2]}
        </h2>
        <p className="mt-6 max-w-md text-base leading-relaxed text-neutral-500">{c.text}</p>
      </Reveal>
    </section>
  );
}

export default function Home() {
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => { supabase.auth.getSession().then(({ data }) => setSignedIn(!!data.session)); }, []);
  const start = signedIn ? "/family" : "/login";

  return (
    <main>
      <section className="relative flex min-h-screen flex-col overflow-hidden bg-white text-neutral-900">
        {/* The meadow fills the lower part and fades up into the white page. */}
        <div aria-hidden className="absolute inset-x-0 bottom-0 h-[62%]">
          <StillSunsetMeadow horizon={66} />
          <div className="pointer-events-none absolute inset-x-0 top-0 h-1/2 bg-linear-to-b from-white via-white/70 to-transparent" />
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-28 bg-linear-to-t from-white to-transparent" />
        </div>

        <header className="relative flex items-center justify-between gap-4 px-6 py-6 sm:px-12">
          <Link href="/" className={`text-3xl leading-none ${display.className}`}>The Last Human</Link>
          <nav className="hidden gap-9 text-[15px] text-neutral-500 md:flex">
            {CHAPTERS.map((c, i) => (
              <a key={c.nav} href={`#chapter-${i + 1}`} className="transition-colors hover:text-black">{c.nav}</a>
            ))}
            <Link href={start} className="transition-colors hover:text-black">{signedIn ? "Your family" : "Sign in"}</Link>
          </nav>
          <Link href={start} className={`${PILL} shrink-0 px-6 py-3 text-sm`}>Preserve a Story</Link>
        </header>

        <div className="pointer-events-none relative mx-auto max-w-5xl px-6 pt-[6vh] text-center">
          <h1 className={`text-balance text-6xl leading-[0.95] tracking-tight sm:text-8xl ${display.className}`}>
            <Words text="One day," delay={0.2} />
            <Words text="the stories" delay={0.45} className="text-neutral-500" />
            <Words text="will stop." delay={0.7} />
          </h1>
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.1, duration: 0.8 }}>
            <p className="mx-auto mt-6 max-w-md text-base leading-relaxed text-neutral-500">
              The stories of childhood. The lessons learned. The people we loved. The moments that made us who we are.
              <span className="mt-1 block text-neutral-900">But what if we could keep them alive?</span>
            </p>
            <a href="#story" className={`${PILL} pointer-events-auto mt-8 px-8 py-4 text-xs uppercase tracking-[0.16em]`}>
              Explore the experience <span aria-hidden>&rarr;</span>
            </a>
          </motion.div>
        </div>
      </section>
      <div id="story" className="bg-white text-neutral-900">
        {CHAPTERS.map((_, i) => <Chapter key={i} index={i} />)}
        <section className="bg-linear-to-b from-white via-[#fbe3da] to-[#f8a68e] px-6 py-32 text-center">
          <Reveal>
            <h2 className={`mx-auto max-w-3xl text-balance text-6xl leading-[0.95] tracking-tight sm:text-8xl ${display.className}`}>
              Every life has stories <span className="text-neutral-500">worth</span> remembering.
            </h2>
            <Link href={start} className={`${PILL} mt-10 px-8 py-4 text-xs uppercase tracking-[0.16em]`}>Preserve a story <span aria-hidden>&rarr;</span></Link>
          </Reveal>
        </section>
        <footer className="flex flex-wrap items-center justify-between gap-3 bg-[#f8a68e] px-6 py-8 text-sm sm:px-12">
          <span className={`text-2xl ${display.className}`}>The Last Human</span>
          <span className="text-neutral-800">Their voices, memories and stories.</span>
        </footer>
      </div>
    </main>
  );
}
