"use client";

import { useEffect, useState } from "react";
import { api, LANGUAGES, message, narrate } from "@/lib/api";
import type { MemorySummary, Voice } from "@/lib/types";
import { Busy, ErrorNote } from "./ui";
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
