"use client";

import { Mic, Pause, Send, SkipForward, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiStream, message, toWav } from "@/lib/api";
import type { AgentFaceState } from "@/lib/agent-stage";
import type { Profile, Turn } from "@/lib/types";
import { VoiceSession } from "@/lib/voice";
import { TwoEyes } from "./two-eyes";
import { ErrorNote } from "./ui";

type Phase = "ready" | "starting" | "listening" | "thinking" | "searching" | "voicing" | "speaking" | "paused";

const CAPTION: Record<Phase, string> = {
  ready: "Tap to begin",
  starting: "Opening the microphone…",
  listening: "I'm listening — ask anything",
  thinking: "Taking that in…",
  searching: "Looking through their memories…",
  voicing: "Finding the voice…",
  speaking: "Speaking — tap the face to interrupt",
  paused: "Paused",
};

const FACE: Record<Phase, AgentFaceState> = {
  ready: "idle", starting: "thinking", listening: "listening", thinking: "thinking", searching: "searching", voicing: "thinking", speaking: "speaking", paused: "idle",
};

/** A continuous spoken conversation: listen, answer aloud, listen again. */
export function Converse({
  profile, ask, turns, onClose, onViewSources, heading, intro, typed,
}: {
  profile: Profile;
  ask: (question: string, spokenLanguage: string | null) => Promise<Turn>;
  turns: Turn[];
  onClose: () => void;
  onViewSources?: () => void;
  heading?: string;
  intro?: string;
  typed?: boolean;
}) {
  const [phase, setPhase] = useState<Phase>("ready");
  const [heard, setHeard] = useState("");
  const [error, setError] = useState("");
  const session = useRef<VoiceSession | null>(null);
  const askRef = useRef(ask);
  askRef.current = ask;

  const [draft, setDraft] = useState("");
  const round = useRef(0);

  const stop = useCallback(() => {
    round.current++;
    session.current?.close();
    session.current = null;
  }, []);
  useEffect(() => stop, [stop]);

  /** Say a reply aloud. False if there was nothing to play. */
  async function speak(voice: VoiceSession, turn: Turn) {
    try {
      if (turn.speechId) {
        setPhase("voicing");
        await voice.playStream(await apiStream(`/chat/${profile.profile_id}/speech/${turn.speechId}`), () => setPhase("speaking"));
      }
      else if (turn.audioUrl) await voice.play(turn.audioUrl);
      else return false;
      return true;
    } catch (e) {
      setError(message(e));
      return false;
    }
  }

  async function start() {
    stop();
    setError("");
    setPhase("starting");
    const voice = new VoiceSession();
    session.current = voice;
    const current = () => session.current === voice;
    try {
      await voice.open();
      let silent = 0;
      while (current()) {
        setPhase("listening");
        const blob = await voice.listen();
        if (!current()) return;
        if (!blob) {
          // Do not leave the microphone open in an empty room.
          if (++silent >= 3) break;
          continue;
        }
        silent = 0;
        setPhase("thinking");
        const { wav } = await toWav(blob);
        const said = await api<{ text: string; language: string }>(`/chat/${profile.profile_id}/transcribe`, "POST", wav);
        if (!current()) return;
        if (!said.text.trim()) continue;
        setHeard(said.text);
        setPhase("searching");
        const turn = await askRef.current(said.text.slice(0, 2000), said.language);
        if (!current()) return;
        setHeard("");
        setPhase("speaking");
        // Speech can fail while the written answer succeeds: leave time to read it.
        if (!(await speak(voice, turn))) await new Promise((resolve) => setTimeout(resolve, 6000));
      }
      if (current()) { stop(); setPhase("paused"); }
    } catch (e) {
      if (!current()) return;
      stop();
      setPhase("paused");
      setError(e instanceof DOMException && e.name === "NotAllowedError" ? "Please allow microphone access to talk." : message(e));
    }
  }

  /** A typed line: same answer and voice, without opening the microphone. */
  async function write(e: React.FormEvent) {
    e.preventDefault();
    const text = draft.trim();
    if (!text) return;
    stop();
    const mine = round.current;
    const voice = new VoiceSession();
    voice.wake();
    session.current = voice;
    setDraft("");
    setError("");
    setHeard(text);
    setPhase("searching");
    try {
      const turn = await askRef.current(text, null);
      if (mine !== round.current) return;
      setHeard("");
      setPhase("speaking");
      await speak(voice, turn);
      if (mine === round.current) { stop(); setPhase("paused"); }
    } catch (err) {
      if (mine !== round.current) return;
      stop();
      setHeard("");
      setPhase("paused");
      setError(message(err));
    }
  }

  const last = turns.at(-1);
  const live = phase !== "ready" && phase !== "paused";
  const tapFace = () => (live ? session.current?.skip() : start());

  return (
    <motion.div role="dialog" aria-modal="true" aria-label={`Conversation about ${profile.display_name}`} className="fixed inset-0 z-50 flex flex-col overflow-y-auto bg-night" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.5 }}>
      <div className="flex min-h-full flex-col items-center px-4 py-5">
        <div className="flex w-full max-w-3xl items-center justify-between">
          <p className="eyebrow">{heading ?? `AI companion to ${profile.display_name}’s archive`}</p>
          <button className="btn-ghost" onClick={() => { stop(); onClose(); }}><X size={15} /> End</button>
        </div>

        <div className="flex w-full max-w-2xl flex-1 flex-col items-center justify-center gap-6 py-6 text-center">
          <button type="button" onClick={tapFace} aria-label={live ? "Finish this turn" : "Start talking"} className="cursor-pointer rounded-full">
            <TwoEyes state={FACE[phase]} level={session.current && (phase === "listening" || phase === "speaking") ? session.current.level : undefined} size="min(320px, 68vw)" />
          </button>
          <p role="status" data-phase={phase} className="text-sm text-gold">{CAPTION[phase]}</p>

          <div className="min-h-32 w-full" aria-live="polite">
            <AnimatePresence mode="wait">
              <motion.div key={heard || last?.id || "empty"} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.45 }}>
                {heard ? (
                  <p className="font-serif text-2xl italic text-sepia">&ldquo;{heard}&rdquo;</p>
                ) : last ? (
                  <>
                    <p className="text-sm italic text-sepia">{last.question}</p>
                    <p className="mt-2 font-serif text-2xl leading-snug sm:text-3xl">{last.answer}</p>
                    {(last.status === "from_memories" || last.status === "filled_in") && (
                      <p className="mt-3 text-xs text-sepia"><span className="chip">{last.status === "from_memories" ? "Draws on their memories" : "Filled in — not from a memory"}</span></p>
                    )}
                    {last.sources.length > 0 && (
                      <button className="mt-3 cursor-pointer text-sm text-gold underline underline-offset-4" onClick={() => { stop(); onViewSources?.(); }}>
                        View sources
                      </button>
                    )}
                    {(last.audioUrl || last.speechId) && <p className="mt-2 text-[11px] text-sepia">Spoken by an AI-generated voice — not an original recording.</p>}
                  </>
                ) : (
                  <p className="font-serif text-2xl text-sepia">{intro ?? "Ask about their childhood, their work, the people they loved."}</p>
                )}
              </motion.div>
            </AnimatePresence>
          </div>
          <ErrorNote text={error} />
          {typed && (
            <form onSubmit={write} className="flex w-full max-w-md gap-2">
              <input className="field min-w-0 flex-1" aria-label="Type a message" placeholder="Or type to them…" maxLength={2000} value={draft} onChange={(e) => setDraft(e.target.value)} />
              <button className="btn" disabled={!draft.trim() || phase === "searching"}><Send size={14} /> Send</button>
            </form>
          )}

          <div className="flex flex-wrap justify-center gap-3">
            {!live && <button className="btn" onClick={start}><Mic size={16} /> {phase === "paused" ? "Resume talking" : "Start talking"}</button>}
            {phase === "listening" && <button className="btn" onClick={() => session.current?.skip()}><Send size={15} /> Send now</button>}
            {(phase === "voicing" || phase === "speaking") && <button className="btn" onClick={() => session.current?.skip()}><SkipForward size={15} /> Skip</button>}
            {live && <button className="btn-ghost" onClick={() => { stop(); setHeard(""); setPhase("paused"); }}><Pause size={15} /> Pause</button>}
          </div>
        </div>
      </div>
    </motion.div>
  );
}
