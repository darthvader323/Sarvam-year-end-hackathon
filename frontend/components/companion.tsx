"use client";

import { AudioLines } from "lucide-react";
import { AnimatePresence } from "motion/react";
import { useState } from "react";
import { api, replyLanguage } from "@/lib/api";
import type { Profile, Turn, Voice } from "@/lib/types";
import { Converse } from "./converse";
import { TheirVoice } from "./their-voice";
import { TwoEyes } from "./two-eyes";

/** An AI portrayal of the person: free conversation, in their voice once it is approved. */
export function Companion({ profile, onChange }: { profile: Profile; onChange: () => void }) {
  const name = profile.display_name;
  const [voices, setVoices] = useState<Voice[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [talking, setTalking] = useState(false);
  const voice = voices.find((v) => v.status === "approved");

  async function ask(text: string, spokenLanguage: string | null): Promise<Turn> {
    const language = replyLanguage(text, spokenLanguage);
    const reply = await api(`/chat/${profile.profile_id}/companion`, "POST", {
      message: text,
      history: turns.slice(-6).flatMap((t) => [{ role: "user", content: t.question }, { role: "assistant", content: t.answer.slice(0, 2000) }]),
      response_language: language,
      voice_profile_id: voice?.voice_profile_id ?? null,
    });
    const turn: Turn = {
      id: crypto.randomUUID(), question: text, answer: reply.answer,
      status: reply.from_memories ? "from_memories" : "filled_in", sources: [], audioUrl: null, speechId: reply.speech_id,
    };
    setTurns((t) => [...t, turn]);
    return turn;
  }

  return (
    <div className="space-y-5">
      <section className="panel flex flex-col items-center gap-3 text-center !p-5">
        <TwoEyes state="idle" size="min(150px, 40vw, 17svh)" />
        <h2 className="text-3xl">Talk with {name}</h2>
        <p className="max-w-md text-sm text-sepia">
          An AI portrayal built from their memories. It chats like a person would, so some of what it says is filled in and is not their words.
        </p>
        <button className="btn px-8 py-3.5 text-base" onClick={() => setTalking(true)}><AudioLines size={18} /> Start a conversation</button>
        <p className="text-xs text-sepia">{voice ? "Speaks in their cloned voice." : "Speaks in a storyteller voice until theirs is ready."}</p>
      </section>

      {/* Not shown here (it lives in Settings), but it finds their voice, and copies it if there is none yet. */}
      <div hidden><TheirVoice profile={profile} onChange={onChange} onVoices={setVoices} /></div>

      <AnimatePresence>
        {talking && (
          <Converse
            profile={profile}
            turns={turns}
            ask={ask}
            heading={`AI portrayal of ${name} — not really them`}
            intro="Say hello, ask about their life, or just tell them about your day."
            onClose={() => setTalking(false)}
          />
        )}
      </AnimatePresence>
    </div>
  );
}
