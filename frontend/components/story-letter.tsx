import { Kalam } from "next/font/google";

// A handwriting face that writes both Devanagari and Latin.
const hand = Kalam({ subsets: ["devanagari", "latin"], weight: ["300", "400"] });

// Fine paper grain, drawn by the browser.
const GRAIN = `url("data:image/svg+xml,${encodeURIComponent(
  "<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 .45 0 0 0 0 .3 0 0 0 0 .16 0 0 0 .22 0'/></filter><rect width='180' height='180' filter='url(#n)'/></svg>",
)}")`;

// Unevenly torn top and bottom.
const TORN = `polygon(${[
  ...Array.from({ length: 25 }, (_, i) => `${(i / 24) * 100}% ${[3, 0, 4, 1, 5][i % 5]}px`),
  ...Array.from({ length: 25 }, (_, i) => `${100 - (i / 24) * 100}% calc(100% - ${[2, 5, 0, 4, 1][i % 5]}px)`),
].join(",")})`;

const Tape = ({ className }: { className: string }) => (
  <span aria-hidden className={`absolute z-10 h-7 w-24 border-x border-dashed border-white/50 bg-[#f4dfae]/65 shadow-[0_1px_2px_rgb(90_60_20/0.2)] ${className}`} />
);

/** A page from an old notebook: the story as it was written down. */
export default function StoryLetter() {
  return (
    <div className="relative mx-auto w-full max-w-xl -rotate-[1.5deg] text-left">
      <Tape className="-left-5 top-3 -rotate-45" />
      <Tape className="-right-5 top-3 rotate-45" />
      {/* The shadow sits on a wrapper, since the torn edge would cut it off. */}
      <div className="drop-shadow-[0_22px_22px_rgb(90_45_20/0.35)]">
        <div
          className={`relative pb-7 pl-14 pr-6 pt-6 sm:pl-20 sm:pr-10 ${hand.className}`}
          style={{ clipPath: TORN, background: `${GRAIN}, radial-gradient(140% 100% at 25% 0%, #fffcf3, #f5e8cd 65%, #dfc596)` }}
        >
          {/* margin line and punched holes */}
          <span aria-hidden className="absolute inset-y-0 left-10 w-px bg-[#c4574a]/45 sm:left-14" />
          {["22%", "50%", "78%"].map((top) => <span key={top} aria-hidden className="absolute left-3 size-3 rounded-full bg-[#b99b72]/45 shadow-[inset_0_1px_2px_rgb(60_30_10/0.6)] sm:left-5" style={{ top }} />)}

          <p className="text-right text-base text-[#8a6a4c]">14 मार्च 1972</p>
          <p
            lang="hi"
            className="mt-2 text-xl font-light leading-10 text-[#22324f] sm:text-2xl"
            style={{ backgroundImage: "repeating-linear-gradient(transparent 0 36px, rgb(84 110 160 / 0.28) 36px 37px, transparent 37px 40px)" }}
          >
            पहली तनख़्वाह से साइकिल ख़रीदी थी। उस शाम घंटी बजाते हुए पूरे मोहल्ले को घुमाया था…
          </p>
          <div className="mt-3 flex items-end justify-between gap-4">
            {/* a bicycle, doodled in the same ink */}
            <svg aria-hidden viewBox="0 0 120 70" className="h-14 -rotate-3 text-[#22324f] sm:h-16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
              <circle cx="24" cy="48" r="18" />
              <circle cx="96" cy="48" r="18" />
              <path d="M24 48 44 22h38L60 48H24m20-26 16 26M96 48 80 14h10M44 22l-4-8m-6 0h13M60 48l5 8h6" />
              <circle cx="60" cy="48" r="4" />
              <path d="M95 8c4-3 8-3 11-1m-9 7c4-1 7 0 10 2" strokeWidth="1" />
            </svg>
            <p className="text-right text-xl text-[#7a3f2c]">The first bicycle, 1972<span lang="hi" className="block text-lg text-[#22324f]">— नाना</span></p>
          </div>
        </div>
      </div>
    </div>
  );
}
