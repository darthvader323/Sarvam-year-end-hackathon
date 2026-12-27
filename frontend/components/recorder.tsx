"use client";

import { Mic, Pause, Play, RotateCcw, Square, Upload } from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { message, toWav } from "@/lib/api";
import { ErrorNote } from "./ui";
import { WavePlayer } from "./wave-player";

export type Clip = {
  wav: Blob;
  seconds: number | null;
  url: string;
  mimeType: string;
  fileName?: string;
};
type State = "idle" | "recording" | "paused" | "done";

const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;
const ACCEPTED_EXTENSIONS = new Set(["mp3", "m4a", "wav", "ogg"]);
const MIME_BY_EXT: Record<string, string> = {
  mp3: "audio/mpeg",
  m4a: "audio/mp4",
  wav: "audio/wav",
  ogg: "audio/ogg",
};
const ALLOWED_UPLOAD_MIMES = new Set([
  "audio/mpeg",
  "audio/mp3",
  "audio/mp4",
  "audio/m4a",
  "audio/x-m4a",
  "audio/wav",
  "audio/x-wav",
  "audio/wave",
  "audio/ogg",
]);

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const formatSize = (bytes: number) =>
  bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

function inferMimeType(blob: Blob, fileName?: string): string {
  const ext = fileName?.split(".").pop()?.toLowerCase() ?? "";
  if (ext && MIME_BY_EXT[ext]) return MIME_BY_EXT[ext];
  const raw = blob.type.split(";")[0].trim().toLowerCase();
  if (raw === "audio/mp3") return "audio/mpeg";
  if (raw === "audio/x-m4a" || raw === "audio/m4a") return "audio/mp4";
  if (raw === "audio/x-wav" || raw === "audio/wave") return "audio/wav";
  if (ALLOWED_UPLOAD_MIMES.has(raw)) return raw;
  return "audio/wav";
}

/** Record from the microphone, or upload an audio file (.mp3, .m4a, .wav, .ogg). */
export function Recorder({
  onClip,
  onState,
  disabled,
}: {
  onClip: (clip: Clip | null) => void;
  onState?: (state: State) => void;
  disabled?: boolean;
}) {
  const [state, setStateValue] = useState<State>("idle");
  const [seconds, setSeconds] = useState(0);
  const [clip, setClip] = useState<Clip | null>(null);
  const [error, setError] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const context = useRef<AudioContext | null>(null);
  const bars = useRef<HTMLDivElement>(null);
  const halo = useRef<HTMLSpanElement>(null);
  const urlRef = useRef<string | null>(null);

  const setState = (next: State) => { setStateValue(next); onState?.(next); };

  const revokeUrl = () => {
    if (urlRef.current) {
      URL.revokeObjectURL(urlRef.current);
      urlRef.current = null;
    }
  };

  useEffect(() => {
    if (state !== "recording") return;
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [state]);

  // Release the microphone and preview URL if the user leaves mid-recording.
  useEffect(() => () => {
    recorder.current?.stream.getTracks().forEach((t) => t.stop());
    context.current?.close().catch(() => {});
    revokeUrl();
  }, []);

  /** Draw the loudness of the microphone as it comes in. */
  function watch(stream: MediaStream) {
    const audio = new AudioContext();
    context.current = audio;
    const analyser = audio.createAnalyser();
    analyser.fftSize = 512;
    audio.createMediaStreamSource(stream).connect(analyser);
    const data = new Float32Array(analyser.fftSize);
    const history: number[] = [];
    const draw = () => {
      if (audio.state === "closed") return;
      analyser.getFloatTimeDomainData(data);
      const paused = recorder.current?.state === "paused";
      const level = paused ? 0 : Math.min(1, Math.sqrt(data.reduce((s, x) => s + x * x, 0) / data.length) * 7);
      history.push(level);
      const nodes = bars.current?.children;
      if (nodes) {
        if (history.length > nodes.length) history.shift();
        for (let i = 0; i < nodes.length; i++) (nodes[i] as HTMLElement).style.height = `${6 + (history[history.length - 1 - i] ?? 0) * 94}%`;
      }
      if (halo.current) halo.current.style.transform = `scale(${1 + level * 0.7})`;
      requestAnimationFrame(draw);
    };
    draw();
  }

  async function finish(blob: Blob, fileName?: string) {
    setError("");
    if (blob.size > MAX_UPLOAD_BYTES) {
      setError("That file is larger than 50 MB. Please choose a shorter or compressed audio file.");
      setState("idle");
      return;
    }

    if (fileName) {
      const ext = fileName.split(".").pop()?.toLowerCase() ?? "";
      const rawMime = blob.type.split(";")[0].trim().toLowerCase();
      if (!ACCEPTED_EXTENSIONS.has(ext) && !ALLOWED_UPLOAD_MIMES.has(rawMime)) {
        setError("Unsupported file type. Please choose an .mp3, .m4a, .wav, or .ogg audio file.");
        setState("idle");
        return;
      }
    }

    try {
      const converted = await toWav(blob);
      // WAV is much larger than compressed audio: send a long file as it is instead.
      if (converted.wav.size > MAX_UPLOAD_BYTES) throw new Error("too large as WAV");
      revokeUrl();
      const url = URL.createObjectURL(converted.wav);
      urlRef.current = url;
      const next: Clip = { ...converted, url, mimeType: "audio/wav", fileName };
      setClip(next);
      setState("done");
      onClip(next);
    } catch {
      // WhatsApp .ogg Opus or large .m4a/.mp3 files may fail browser decoding;
      // upload the raw file directly so backend FFmpeg + Saaras can handle it.
      if (fileName) {
        const mimeType = inferMimeType(blob, fileName);
        revokeUrl();
        const url = URL.createObjectURL(blob);
        urlRef.current = url;
        const next: Clip = { wav: blob, seconds: null, url, mimeType, fileName };
        setClip(next);
        setState("done");
        onClip(next);
        return;
      }
      setError("That audio could not be read. Try recording again or choose another file.");
      setState("idle");
    }
  }

  async function start() {
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: Blob[] = [];
      const mr = new MediaRecorder(stream);
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        context.current?.close().catch(() => {});
        finish(new Blob(chunks, { type: mr.mimeType }));
      };
      mr.start();
      recorder.current = mr;
      setSeconds(0);
      setState("recording");
      watch(stream);
    } catch (e) {
      setError(`Microphone unavailable: ${message(e)}`);
    }
  }

  function reset() {
    revokeUrl();
    setClip(null);
    setState("idle");
    setSeconds(0);
    onClip(null);
  }

  const live = state === "recording" || state === "paused";

  return (
    <div className="flex flex-col items-center gap-4">
      <ErrorNote text={error} />
      {state !== "done" && (
        <>
          <div className="relative grid size-32 place-items-center">
            <span ref={halo} aria-hidden className={`absolute size-24 rounded-full transition-colors ${live ? "bg-peach/50" : "bg-peach/25"}`} />
            <motion.button
              type="button"
              disabled={disabled}
              aria-label={live ? "Stop recording" : "Start recording"}
              onClick={live ? () => recorder.current?.stop() : start}
              whileHover={{ scale: 1.06 }}
              whileTap={{ scale: 0.95 }}
              className={`relative grid size-20 cursor-pointer place-items-center rounded-full text-night shadow-[0_0_40px_rgb(248_166_142/0.35)] disabled:opacity-40 ${live ? "bg-red-400" : "bg-linear-to-b from-amber to-gold"}`}
            >
              {live ? <Square size={26} fill="currentColor" /> : <Mic size={32} />}
            </motion.button>
          </div>
          <p role="status" className="text-xs uppercase tracking-[0.25em] text-sepia">
            {state === "recording"
              ? "Recording — tap Stop when finished"
              : state === "paused"
                ? "Paused — tap Stop when finished or Resume"
                : "Tap to record"}
          </p>
        </>
      )}
      {live && (
        <>
          <p className="font-serif text-4xl tabular-nums">{clock(seconds)}</p>
          <div ref={bars} aria-hidden className="flex h-16 w-full max-w-md items-center justify-center gap-[3px]">
            {Array.from({ length: 48 }, (_, i) => <span key={i} className="w-1 rounded-full bg-peach" style={{ height: "6%" }} />)}
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2">
            {state === "recording" ? (
              <button className="btn-ghost" onClick={() => { recorder.current?.pause(); setState("paused"); }}><Pause size={14} /> Pause</button>
            ) : (
              <button className="btn-ghost" onClick={() => { recorder.current?.resume(); setState("recording"); }}><Play size={14} /> Resume</button>
            )}
            <button className="btn" onClick={() => recorder.current?.stop()}><Square size={14} fill="currentColor" /> Stop &amp; finish</button>
          </div>
        </>
      )}
      {state === "idle" && (
        <label className="btn-ghost cursor-pointer">
          <Upload size={14} /> Upload audio
          <input
            type="file"
            accept=".mp3,.m4a,.wav,.ogg,audio/mpeg,audio/mp4,audio/x-m4a,audio/wav,audio/x-wav,audio/ogg"
            disabled={disabled}
            className="sr-only"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) finish(file, file.name);
              e.target.value = "";
            }}
          />
        </label>
      )}
      {state === "done" && clip && (
        <div className="w-full max-w-md space-y-3">
          {clip.fileName && (
            <p className="truncate text-center text-xs text-sepia">
              {clip.fileName} · {formatSize(clip.wav.size)}
              {clip.seconds != null ? ` · ${clock(clip.seconds)}` : " · raw upload"}
            </p>
          )}
          <WavePlayer src={clip.url} />
          <button className="btn-ghost mx-auto flex" onClick={reset} disabled={disabled}><RotateCcw size={14} /> Choose or record again</button>
        </div>
      )}
    </div>
  );
}
