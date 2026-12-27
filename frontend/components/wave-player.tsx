"use client";

import { Pause, Play, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";

const BARS = 56;
const clock = (s: number) => (Number.isFinite(s) ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "–:––");

/** Read the real shape of the audio. Falls back to flat bars if it cannot be fetched. */
async function peaksOf(src: string) {
  const context = new AudioContext();
  try {
    const audio = await context.decodeAudioData(await (await fetch(src)).arrayBuffer());
    const data = audio.getChannelData(0);
    const step = Math.floor(data.length / BARS);
    const peaks = Array.from({ length: BARS }, (_, i) => {
      let max = 0;
      for (let j = i * step; j < (i + 1) * step; j += 8) max = Math.max(max, Math.abs(data[j]));
      return max;
    });
    const top = Math.max(...peaks, 0.01);
    return { peaks: peaks.map((p) => p / top), seconds: audio.duration };
  } finally {
    context.close();
  }
}

export function WavePlayer({ src, ai, start, autoPlay }: { src: string; ai?: boolean; start?: number | null; autoPlay?: boolean }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [peaks, setPeaks] = useState<number[]>(() => Array(BARS).fill(0.3));
  const [seconds, setSeconds] = useState(NaN);
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [autoplayBlocked, setAutoplayBlocked] = useState(false);
  const [playError, setPlayError] = useState("");

  useEffect(() => {
    setAutoplayBlocked(false);
    setPlayError("");
    if (autoPlay && src && audio.current) {
      audio.current.play().catch((err) => {
        if (err instanceof DOMException && err.name === "NotAllowedError") {
          setAutoplayBlocked(true);
        } else if (err instanceof DOMException && err.name === "AbortError") {
          // Normal when source changes or element unmounts quickly.
        } else {
          setPlayError("Audio could not be played in this browser.");
        }
      });
    }
  }, [src, autoPlay]);

  useEffect(() => {
    let live = true;
    peaksOf(src).then((r) => { if (live) { setPeaks(r.peaks); setSeconds(r.seconds); } }).catch(() => {});
    return () => { live = false; };
  }, [src]);

  // Follow playback smoothly while playing.
  useEffect(() => {
    if (!playing) return;
    let frame = requestAnimationFrame(function tick() {
      setAt(audio.current?.currentTime ?? 0);
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  const length = Number.isFinite(seconds) ? seconds : audio.current?.duration ?? NaN;
  const progress = Number.isFinite(length) && length > 0 ? at / length : 0;

  return (
    <div className="w-full">
      <div className="flex items-center gap-3 rounded-full bg-umber/80 py-2 pl-2 pr-4 ring-1 ring-gold/15">
        <button
          type="button"
          aria-label={playing ? "Pause" : "Play"}
          className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-full bg-gold text-night transition hover:shadow-[0_0_20px_rgb(248_166_142/0.5)]"
          onClick={() => {
            if (!audio.current || !src) return;
            if (playing) {
              audio.current.pause();
            } else {
              setPlayError("");
              audio.current.play().catch((err) => {
                if (err instanceof DOMException && err.name === "AbortError") return;
                setPlayError(
                  err instanceof DOMException && err.name === "NotAllowedError"
                    ? "Playback was blocked by the browser. Please click play again."
                    : "Audio could not be loaded. Wait a moment or try reloading the recording.",
                );
              });
            }
          }}
        >
          {playing ? <Pause size={16} /> : <Play size={16} />}
        </button>
        <div
          className="flex h-10 min-w-0 flex-1 cursor-pointer items-center gap-[2px]"
          onClick={(e) => {
            const box = e.currentTarget.getBoundingClientRect();
            if (audio.current && Number.isFinite(length)) audio.current.currentTime = ((e.clientX - box.left) / box.width) * length;
            setAt(audio.current?.currentTime ?? 0);
          }}
        >
          {peaks.map((p, i) => {
            const near = playing && Math.abs(i / BARS - progress) < 0.04;
            return <span key={i} className={`flex-1 rounded-full transition-all duration-150 ${i / BARS < progress ? "bg-amber" : "bg-sepia/35"}`} style={{ height: `${10 + p * (near ? 90 : 72)}%` }} />;
          })}
        </div>
        <span className="shrink-0 font-mono text-xs tabular-nums text-sepia">{clock(playing || at ? at : length)}</span>
        <audio
          ref={audio}
          src={src}
          autoPlay={autoPlay}
          preload="metadata"
          onLoadedMetadata={(e) => { if (start != null) e.currentTarget.currentTime = start; }}
          onPlay={() => { setPlaying(true); setAutoplayBlocked(false); setPlayError(""); }}
          onPause={() => setPlaying(false)}
          onError={() => {
            setPlaying(false);
            if (src) setPlayError("Audio could not be loaded. The link may have expired or the format is unsupported.");
          }}
          onTimeUpdate={(e) => setAt(e.currentTarget.currentTime)}
        />
      </div>
      {autoplayBlocked && !playing && !playError && (
        <p className="mt-1.5 pl-3 text-xs text-amber">Tap play to listen.</p>
      )}
      {playError && (
        <p className="mt-1.5 pl-3 text-xs text-red-600">{playError}</p>
      )}
      {ai !== undefined && (
        <p className="mt-1.5 flex items-center gap-1.5 pl-3 text-[11px] text-sepia">
          {ai ? <><Sparkles size={11} className="text-amber" /> AI-generated voice — not an original recording.</> : "Original recording"}
        </p>
      )}
    </div>
  );
}
