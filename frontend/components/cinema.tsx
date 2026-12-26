"use client";

import { Pause, Play, SkipBack, SkipForward, Sparkles } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { api, message, narrate } from "@/lib/api";
import type { LifeEvent, MemorySummary, Profile } from "@/lib/types";
import { useVoices } from "./keepsakes";
import { Busy, ErrorNote, PageHead, Portrait, Skeleton } from "./ui";

type Scene = MemorySummary & { year: number | null };

/** Approved memories, in life order, told one after another with captions. */
export function Cinema({ profile }: { profile: Profile }) {
  const id = profile.profile_id;
  const voices = useVoices(id);
  const [scenes, setScenes] = useState<Scene[] | null>(null);
  const [index, setIndex] = useState(0);
  const [voice, setVoice] = useState("");
  const [playing, setPlaying] = useState(false);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const audio = useRef<HTMLAudioElement>(null);
  const made = useRef(new Map<string, string>());

  useEffect(() => {
    Promise.all([
      api<MemorySummary[]>(`/memories?profile_id=${id}&verification_status=verified&limit=100`),
      api<{ events: LifeEvent[] }>(`/timeline/${id}`),
    ])
      .then(([memories, timeline]) => setScenes(
        memories
          .map((m) => ({ ...m, year: timeline.events.find((e) => e.memory_id === m.memory_id && e.start_year)?.start_year ?? null }))
          .sort((a, b) => (a.year ?? 9999) - (b.year ?? 9999)),
      ))
      .catch((e) => setError(message(e)));
  }, [id]);

  const scene = scenes?.[index];

  useEffect(() => {
    const player = audio.current;
    if (!playing || !scene || !player) return;
    let live = true;
    (async () => {
      try {
        const key = `${scene.memory_id}:${voice}`;
        if (!made.current.has(key)) {
          setBusy(true);
          made.current.set(key, await narrate({
            profile_id: id, memory_id: scene.memory_id, text: scene.summary, language: scene.language,
            speaker_type: voice ? "cloned" : "preset", voice_profile_id: voice || null,
          }));
        }
        if (!live) return;
        setBusy(false);
        const url = made.current.get(key)!;
        if (player.src !== url) player.src = url;
        await player.play();
      } catch (e) {
        if (!live) return;
        setBusy(false);
        setPlaying(false);
        setError(message(e));
      }
    })();
    return () => { live = false; player.pause(); };
  }, [playing, scene, voice, id]);

  const go = (to: number) => { setProgress(0); setBusy(false); setIndex(Math.max(0, Math.min(to, (scenes?.length ?? 1) - 1))); };

  return (
    <div className="mx-auto max-w-3xl space-y-8">
      <PageHead eyebrow="Memory cinema" title="A life, told aloud." sub="Approved memories become a narrated story. Photographs shown are only ones your family added." />
      <ErrorNote text={error} />
      {!scenes && !error && <Skeleton rows={1} />}
      {scenes?.length === 0 && <p className="text-center text-sepia">Approve a memory and the film begins.</p>}
      {scene && scenes && (
        <>
          <div className="on-dark relative aspect-4/5 overflow-hidden rounded-3xl bg-black ring-1 ring-gold/20 sm:aspect-video">
            <AnimatePresence mode="sync">
              <motion.div key={scene.memory_id} className="absolute inset-0" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 1.4 }}>
                <div className="kenburns absolute inset-0"><Portrait id={id} name={profile.display_name} className="size-full text-6xl opacity-60" /></div>
              </motion.div>
            </AnimatePresence>
            <div className="absolute inset-0 bg-linear-to-t from-black via-black/55 to-transparent" />
            <AnimatePresence mode="wait">
              <motion.div key={scene.memory_id} className="absolute inset-x-0 bottom-0 p-5 text-center sm:p-8" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.8 }}>
                <p className="eyebrow">{scene.year ?? "Date not recorded"}</p>
                <h3 className="mt-2 text-3xl sm:text-4xl">{scene.title}</h3>
                <p className="mx-auto mt-3 max-w-xl text-sm leading-relaxed text-ivory/85 sm:text-base">{scene.summary}</p>
              </motion.div>
            </AnimatePresence>
            <div className="absolute inset-x-0 bottom-0 h-0.5 bg-white/10"><div className="h-full bg-amber" style={{ width: `${progress * 100}%` }} /></div>
          </div>

          <audio
            ref={audio}
            onTimeUpdate={(e) => setProgress(e.currentTarget.currentTime / (e.currentTarget.duration || 1))}
            onEnded={() => (index + 1 < scenes.length ? go(index + 1) : setPlaying(false))}
          />
          <div className="flex flex-wrap items-center justify-center gap-3">
            <button className="btn-ghost" aria-label="Previous scene" disabled={index === 0} onClick={() => go(index - 1)}><SkipBack size={16} /></button>
            <button className="btn" onClick={() => { setError(""); setPlaying(!playing); }}>{playing ? <><Pause size={16} /> Pause</> : <><Play size={16} /> Play</>}</button>
            <button className="btn-ghost" aria-label="Next scene" disabled={index === scenes.length - 1} onClick={() => go(index + 1)}><SkipForward size={16} /></button>
            {voices.length > 0 && (
              <select className="field !w-auto" aria-label="Narrator" value={voice} onChange={(e) => setVoice(e.target.value)}>
                <option value="">Storyteller voice</option>
                {voices.map((v) => <option key={v.voice_profile_id} value={v.voice_profile_id}>Cloned: {v.display_name}</option>)}
              </select>
            )}
          </div>
          <p className="flex items-center justify-center gap-1.5 text-xs text-sepia"><Sparkles size={12} className="text-amber" /> Narration is an AI-generated voice · Scene {index + 1} of {scenes.length}</p>
          {busy && <div className="flex justify-center"><Busy text="Preparing the narration…" /></div>}
        </>
      )}
    </div>
  );
}
