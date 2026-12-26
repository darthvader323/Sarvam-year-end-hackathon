"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { api, LANGUAGES, message, narrate } from "@/lib/api";
import type { MemorySummary, Profile, Voice } from "@/lib/types";
import { Companion } from "./companion";
import { Busy, ErrorNote, PageHead, Portrait, Skeleton } from "./ui";
import { WavePlayer } from "./wave-player";

export const languageName = (code: string) => LANGUAGES.find(([c]) => c === code)?.[1] ?? code;

/** Approved, consented voices only. */
export function useVoices(profileId: string) {
  const [voices, setVoices] = useState<Voice[]>([]);
  useEffect(() => {
    api<Voice[]>(`/voices?profile_id=${profileId}`).then((v) => setVoices(v.filter((x) => x.status === "approved"))).catch(() => {});
  }, [profileId]);
  return voices;
}

/** Turn one memory's story into narrated audio. */
export function Keepsake({ memory, text }: { memory: MemorySummary; text: string }) {
  const voices = useVoices(memory.profile_id);
  const [voice, setVoice] = useState("");
  const [script, setScript] = useState(text);
  const [audio, setAudio] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function create() {
    setBusy(true);
    setError("");
    try {
      setAudio(await narrate({
        profile_id: memory.profile_id,
        memory_id: memory.memory_id,
        text: script,
        language: memory.language,
        speaker_type: voice ? "cloned" : "preset",
        voice_profile_id: voice || null,
      }));
    } catch (e) {
      setError(message(e));
    }
    setBusy(false);
  }

  return (
    <div className="space-y-3">
      <p className="eyebrow">Voice keepsake · {languageName(memory.language)}</p>
      <textarea className="field" aria-label="Narration script" rows={3} maxLength={5000} value={script} onChange={(e) => setScript(e.target.value)} />
      {!voice && (
        <div className="flex flex-wrap gap-2">
          {["<happy>", "<sad>", "<whisper>", "[LAUGH]", "[SIGH]"].map((tag) => <button key={tag} className="chip cursor-pointer" onClick={() => setScript(`${tag} ${script}`)}>{tag}</button>)}
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <select className="field min-w-0 flex-1" aria-label="Narration voice" value={voice} onChange={(e) => setVoice(e.target.value)}>
          <option value="">Storyteller voice (Bulbul)</option>
          {voices.map((v) => <option key={v.voice_profile_id} value={v.voice_profile_id}>Their cloned voice: {v.display_name}</option>)}
        </select>
        <button className="btn" disabled={busy || !script.trim()} onClick={create}>Create keepsake</button>
      </div>
      {busy && <Busy text="Creating the audio…" />}
      <ErrorNote text={error} />
      {audio && <WavePlayer src={audio} ai autoPlay />}
    </div>
  );
}

function Card({ memory, name }: { memory: MemorySummary; name: string }) {
  const [original, setOriginal] = useState("");
  const [making, setMaking] = useState(false);
  const [error, setError] = useState("");
  return (
    <motion.article className="group panel space-y-4" initial={{ opacity: 0, y: 24 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }}>
      <div className="flex items-center gap-4">
        <Portrait id={memory.profile_id} name={name} className="size-16 rounded-2xl" />
        <div>
          <h3 className="text-2xl leading-tight">{memory.title}</h3>
          <p className="text-xs text-sepia">{name} · {languageName(memory.language)}</p>
        </div>
      </div>
      {original ? <WavePlayer src={original} ai={false} autoPlay /> : (
        <button className="btn-ghost" onClick={() => api(`/recordings/${memory.source_recording_id}/audio-url`).then((r) => setOriginal(r.audio_url)).catch((e) => setError(message(e)))}>Hear the original</button>
      )}
      <button className="btn-ghost ml-2" aria-expanded={making} onClick={() => setMaking(!making)}>Narrate this story</button>
      <AnimatePresence>
        {making && (
          <motion.div className="overflow-hidden" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}>
            <Keepsake memory={memory} text={memory.summary} />
          </motion.div>
        )}
      </AnimatePresence>
      <ErrorNote text={error} />
    </motion.article>
  );
}

export function Keepsakes({ profile, onChange }: { profile: Profile; onChange: () => void }) {
  const [items, setItems] = useState<MemorySummary[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api(`/memories?profile_id=${profile.profile_id}&verification_status=verified&limit=100`).then(setItems).catch((e) => setError(message(e)));
  }, [profile.profile_id]);
  return (
    <div className="mx-auto max-w-2xl space-y-8">
      <Companion profile={profile} onChange={onChange} />
      <PageHead eyebrow="Voice keepsakes" title="Hear their stories." sub="The real recording, or a narrated version — always clearly labelled." />
      <ErrorNote text={error} />
      {!items && !error && <Skeleton />}
      {items?.length === 0 && <p className="text-center text-sepia">Approve a memory and it will appear here.</p>}
      {items?.map((m) => <Card key={m.memory_id} memory={m} name={profile.display_name} />)}
    </div>
  );
}
