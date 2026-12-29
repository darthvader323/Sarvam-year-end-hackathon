"use client";

import { motion, useMotionValueEvent, useScroll, useSpring, useTransform, type MotionValue } from "motion/react";
import { Instrument_Serif } from "next/font/google";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import StoryLetter from "@/components/story-letter";
import { NODES } from "@/components/story-particles";
import { Words } from "@/components/ui";
import { supabase } from "@/lib/api";

// The landing page's condensed display face.
const display = Instrument_Serif({ subsets: ["latin"], weight: "400" });

const PILL = "inline-flex items-center justify-center gap-3 rounded-full bg-black font-medium text-white transition duration-200 hover:bg-neutral-800 active:scale-97";

// Loaded only in the browser, so three.js is not part of any other page.
const StillSunsetMeadow = dynamic(() => import("@/components/still-sunset-meadow"), { ssr: false });
const StoryParticles = dynamic(() => import("@/components/story-particles"), { ssr: false });

// The hour of the day at each scene: sunset, morning, noon, evening, night, sunrise.
const HOURS = [18, 8, 12, 17.8, 22, 30];
const NIGHT = 4;
// Seconds to travel from one scene to the next.
const GLIDE = 1.8;

/** One scene of the story, faded in while the scroll is on it. */
function Scene({ index, at, children }: { index: number; at: MotionValue<number>; children: React.ReactNode }) {
  const opacity = useTransform(at, (s) => Math.min(1, Math.max(0, (0.62 - Math.abs(s - index)) / 0.34)));
  const y = useTransform(at, (s) => (index - s) * 60);
  const visibility = useTransform(opacity, (o) => (o > 0 ? "visible" : "hidden"));
  return (
    <motion.div style={{ opacity, y, visibility }} className="pointer-events-none absolute inset-x-0 top-[13svh] px-6 text-center">
      {children}
    </motion.div>
  );
}

/** A heading with a grey middle, like the headline. */
function Heading({ a, b, c, light }: { a: string; b: string; c: string; light?: boolean }) {
  return (
    <h2 className={`mx-auto max-w-4xl text-balance text-5xl leading-[0.95] tracking-tight sm:text-7xl ${display.className} ${light ? "text-white" : ""}`}>
      {a} <span className={light ? "text-white/65" : "text-neutral-500"}>{b}</span> {c}
    </h2>
  );
}

const Lead = ({ children, light }: { children: React.ReactNode; light?: boolean }) => (
  <p className={`mx-auto mt-5 max-w-lg text-base leading-relaxed ${light ? "text-white/80" : "text-neutral-600"}`}>{children}</p>
);

export default function Home() {
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => { supabase.auth.getSession().then(({ data }) => setSignedIn(!!data.session)); }, []);
  const start = signedIn ? "/family" : "/login";

  const story = useRef<HTMLDivElement>(null);
  const { scrollYProgress } = useScroll({ target: story, offset: ["start start", "end end"] });
  const scrolled = useTransform(scrollYProgress, (p) => p * 5);
  // The day glides between scenes rather than jumping with each notch of the wheel.
  const at = useSpring(scrolled, { stiffness: 55, damping: 18, restDelta: 0.001 });
  // One scroll, one scene: the page comes to rest on each message.
  useEffect(() => {
    const root = document.documentElement;
    root.style.scrollSnapType = "y mandatory";
    // A wheel or trackpad gesture moves exactly one scene (touch and keys use the snap above).
    let last = 0;
    let free = 0;
    let raf = 0;
    const glideTo = (to: number) => {
      cancelAnimationFrame(raf);
      root.style.scrollSnapType = "none"; // snapping would pull each step of the glide back
      const from = window.scrollY;
      const began = performance.now();
      const step = (now: number) => {
        const k = Math.min(1, Math.max(0, (now - began) / (GLIDE * 1000)));
        const eased = k < 0.5 ? 4 * k ** 3 : 1 - (2 - 2 * k) ** 3 / 2;
        window.scrollTo({ top: from + (to - from) * eased, behavior: "instant" });
        if (k < 1) raf = requestAnimationFrame(step);
        else root.style.scrollSnapType = "y mandatory";
      };
      raf = requestAnimationFrame(step);
    };
    const onWheel = (e: WheelEvent) => {
      if (e.ctrlKey) return; // zooming
      // Every movement is held, however small: once one gets through, the browser scrolls on its own and fights the glide.
      e.preventDefault();
      if (Math.abs(e.deltaY) < 4) return; // a twitch
      const now = performance.now();
      const fresh = now - last > 160; // a trackpad's coasting is part of the same gesture
      last = now;
      if (!fresh || now < free) return;
      free = now + GLIDE * 1000;
      const next = Math.min(5, Math.max(0, Math.round(window.scrollY / window.innerHeight) + Math.sign(e.deltaY)));
      glideTo(next * window.innerHeight);
    };
    window.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      cancelAnimationFrame(raf);
      root.style.scrollSnapType = "";
      window.removeEventListener("wheel", onWheel);
    };
  }, []);
  const hour = useRef(HOURS[0]);
  const night = useRef(0);
  const follow = (s: number) => {
    const i = Math.min(4, Math.max(0, Math.floor(s)));
    hour.current = HOURS[i] + (HOURS[i + 1] - HOURS[i]) * Math.min(1, Math.max(0, s - i));
    night.current = Math.min(1, Math.max(0, 1.6 - Math.abs(s - NIGHT) * 2));
  };
  useMotionValueEvent(at, "change", follow);
  // A reload part-way down the page starts at the right hour.
  useEffect(() => follow(at.get()));

  const dark = useTransform(at, (s) => Math.min(1, Math.max(0, 1.6 - Math.abs(s - NIGHT) * 2)));
  const wash = useTransform(dark, (d) => 1 - d);
  const headerColour = useTransform(dark, [0, 1], ["#171717", "#ffffff"]);

  return (
    <main className="bg-white text-neutral-900">
      <div ref={story} className="relative h-[600svh]">
        {/* One resting point per scene; three of them are the header's jump targets. */}
        {[undefined, "story", "voice", undefined, "legacy", undefined].map((id, i) => <span key={i} id={id} className="absolute h-px w-px snap-start snap-always" style={{ top: `${i * 100}svh` }} />)}

        {/* Tall enough for the screen with the address bar hidden, so no white shows below on phones. */}
        <div className="sticky top-0 h-lvh overflow-hidden">
          <div aria-hidden className="absolute inset-0">
            <StillSunsetMeadow horizon={68} timeRef={hour} cloudSpeed={0} />
            <motion.div style={{ opacity: wash }} className="pointer-events-none absolute inset-x-0 top-0 h-3/5 bg-linear-to-b from-white/80 via-white/40 to-transparent" />
          </div>
          <StoryParticles scene={at} night={night} />

          <motion.header style={{ color: headerColour }} className="absolute inset-x-0 top-0 z-10 flex items-center justify-between gap-4 px-6 py-6 sm:px-12">
            <Link href="/" className={`whitespace-nowrap text-2xl leading-none sm:text-3xl ${display.className}`}>The Last Human</Link>
            <nav className="hidden gap-9 text-[15px] opacity-70 md:flex">
              <a href="#story">Stories</a>
              <a href="#voice">Voice</a>
              <a href="#legacy">Legacy</a>
              <Link href={start}>{signedIn ? "Your family" : "Sign in"}</Link>
            </nav>
            <Link href={start} className={`${PILL} shrink-0 px-6 py-3 text-sm`}>Preserve a Story</Link>
          </motion.header>

          <Scene index={0} at={at}>
            <h1 className={`text-balance text-6xl leading-[0.95] tracking-tight sm:text-8xl ${display.className}`}>
              <Words text="One day," delay={0.2} />
              <Words text="the stories" delay={0.45} className="text-neutral-500" />
              <Words text="will stop." delay={0.7} />
            </h1>
            <Lead>The stories of childhood. The lessons learned. The people we loved.<span className="mt-1 block text-neutral-900">But what if we could keep them alive?</span></Lead>
            <a href="#story" className={`${PILL} pointer-events-auto mt-8 px-8 py-4 text-xs uppercase tracking-[0.16em]`}>Explore the experience <span aria-hidden>&darr;</span></a>
          </Scene>

          <Scene index={1} at={at}>
            <Heading a="It starts" b="with a" c="question." />
            <Lead>Remember the stories they told you? Their childhood, their struggles, their first achievements, and a world that no longer exists.</Lead>
            <p className={`mt-[9svh] text-3xl italic sm:text-5xl ${display.className}`}>&ldquo;Nana, tell me about your first bicycle.&rdquo;</p>
          </Scene>

          <Scene index={2} at={at}>
            <Heading a="Their voice," b="kept" c="as it was." />
            <Lead>Their voice carries more than words. It carries emotion, memories, and a part of them that deserves to be preserved.</Lead>
          </Scene>

          <Scene index={3} at={at}>
            <Heading a="Every word," b="written" c="down." />
            <div className="mt-[4svh]"><StoryLetter /></div>
          </Scene>

          <Scene index={4} at={at}>
            <Heading light a="A life" b="you can" c="ask about." />
            <Lead light>What if future generations could ask questions, discover memories, and hear those stories again?</Lead>
          </Scene>
          <motion.div style={{ opacity: dark }} className="pointer-events-none absolute inset-0 text-white">
            <span className={`absolute -translate-x-1/2 whitespace-nowrap text-2xl italic [text-shadow:0_2px_10px_rgb(20_8_30/0.9)] ${display.className}`} style={{ left: `${NODES[3][0] * 100}%`, top: `${NODES[3][1] * 100 - 5}%` }}>The first bicycle, 1972</span>
            <div className="absolute inset-x-0 top-[72svh] px-6 text-center [text-shadow:0_2px_12px_rgb(20_8_30/0.9)]">
              <p className={`text-2xl italic text-white/75 sm:text-3xl ${display.className}`}>&ldquo;Nana, do you still remember that bicycle?&rdquo;</p>
              <p lang="hi" className="mt-3 text-xl sm:text-2xl">&ldquo;बेटा, घंटी बजा-बजाकर पूरा मोहल्ला जगा दिया था…&rdquo;</p>
              <p className="mt-2 text-sm text-white/70">In his voice, from the 1972 memory</p>
            </div>
          </motion.div>

          <Scene index={5} at={at}>
            <Heading a="Every life has stories" b="worth" c="remembering." />
            <Link href={start} className={`${PILL} pointer-events-auto mt-10 px-8 py-4 text-xs uppercase tracking-[0.16em]`}>Preserve a story <span aria-hidden>&rarr;</span></Link>
          </Scene>
        </div>
      </div>
    </main>
  );
}
