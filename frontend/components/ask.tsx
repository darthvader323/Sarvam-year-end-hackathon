"use client";

import { AudioLines, ChevronDown, Plus, Send } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { api, LANGUAGES, message } from "@/lib/api";
import type { Profile, Source, Turn, Voice } from "@/lib/types";
import { Converse } from "./converse";
import { ErrorNote, PageHead, Portrait } from "./ui";
import { WavePlayer } from "./wave-player";

const EXAMPLES = [
  "What was their childhood like?",
  "Tell me about their first job.",
  "What was their relationship with their parents?",
  "What advice did they give their children?",
  "What was life like in their hometown?",
];

const at = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

function Evidence({ source }: { source: Source }) {
  const [memory, setMemory] = useState<{ title: string } | null>(null);
  const [recording, setRecording] = useState<{ title: string | null; created_at: string } | null>(null);
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api(`/memories/${source.memory_id}`).then(setMemory).catch(() => {});
    if (source.recording_id) api(`/recordings/${source.recording_id}`).then(setRecording).catch(() => {});
  }, [source]);

  return (
    <li className="rounded-2xl bg-night/70 p-4 text-sm ring-1 ring-gold/10">
      <p className="text-gold">{memory?.title ?? "Memory"}</p>
      <blockquote className="mt-2 border-l-2 border-gold/50 pl-3 font-serif text-lg leading-snug">{source.excerpt}</blockquote>
      <p className="mt-2 text-xs text-sepia">
        {recording ? `Recording: ${recording.title ?? "Story"} · ${new Date(recording.created_at).toLocaleDateString()}` : "Recording"}
        {source.start_seconds != null && ` · from ${at(source.start_seconds)}`}
      </p>
      {url ? (
        <div className="mt-3"><WavePlayer src={url} start={source.start_seconds} autoPlay ai={false} /></div>
      ) : source.recording_id && (
        <button className="btn-ghost mt-3" onClick={() => api(`/recordings/${source.recording_id}/audio-url`).then((r) => setUrl(r.audio_url)).catch((e) => setError(message(e)))}>
          Hear the original recording
        </button>
      )}
      <ErrorNote text={error} />
    </li>
  );
}

function Answer({ turn, open, onToggle }: { turn: Turn; open: boolean; onToggle: () => void }) {
  return (
    <motion.div className="space-y-3" initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }}>
      <p className="ml-auto w-fit max-w-[85%] rounded-3xl rounded-br-md bg-gold/15 px-4 py-2.5">{turn.question}</p>
      <div className="max-w-[92%] space-y-3 rounded-3xl rounded-bl-md bg-umber/70 px-5 py-4">
        <p className="font-serif text-xl leading-relaxed">{turn.answer}</p>
        {turn.status === "insufficient_evidence" && <p className="text-sm text-amber">Not recorded yet — a good question for the next interview.</p>}
        {turn.status === "conflicting_evidence" && <p className="text-sm text-amber">The recordings differ on this.</p>}
        {turn.audioUrl && <WavePlayer src={turn.audioUrl} ai />}
        {turn.sources.length > 0 && (
          <>
            <button className="flex cursor-pointer items-center gap-1 text-sm text-gold" aria-expanded={open} onClick={onToggle}>
              View sources ({turn.sources.length}) <ChevronDown size={14} className={open ? "rotate-180 transition" : "transition"} />
            </button>
            {open && <ul className="space-y-2">{turn.sources.map((s) => <Evidence key={s.memory_id} source={s} />)}</ul>}
          </>
        )}
      </div>
    </motion.div>
  );
}

export function Ask({ profile }: { profile: Profile }) {
  const id = profile.profile_id;
  const [language, setLanguage] = useState("auto");
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [speak, setSpeak] = useState(true);
  const [voice, setVoice] = useState("");
  const [voices, setVoices] = useState<Voice[]>([]);
  const [busy, setBusy] = useState("");
  const [talking, setTalking] = useState(false);
  const [openSources, setOpenSources] = useState("");
  const [error, setError] = useState("");
  const conversation = useRef("");
  const end = useRef<HTMLDivElement>(null);

  // Pick the last conversation back up where it was left.
  useEffect(() => {
    api<Voice[]>(`/voices?profile_id=${id}`).then((v) => setVoices(v.filter((x) => x.status === "approved"))).catch(() => {});
    api(`/chat/${id}/conversations?limit=100`)
      .then(async (list) => {
        const latest = [...list].sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
        if (!latest || conversation.current) return;
        const full = await api(`/chat/conversations/${latest.conversation_id}`);
        const past: Turn[] = [];
        let asked = "";
        for (const m of full.messages) {
          if (m.role === "user") asked = m.content;
          else past.push({ id: m.message_id, question: asked, answer: m.content, status: m.answer_status, sources: m.sources ?? [], audioUrl: null });
        }
        if (conversation.current) return;
        conversation.current = latest.conversation_id;
        setTurns(past);
      })
      .catch(() => {});
  }, [id]);

  async function send(text: string, spokenLanguage: string | null, aloud: boolean, live = false): Promise<Turn> {
    const detected = LANGUAGES.find(([code]) => code === spokenLanguage)?.[0];
    // "Auto" answers in the language of the question.
    const reply = language !== "auto" ? language : detected ?? (/[ऀ-ॿ]/.test(text) ? "hi-IN" : "en-IN");
    if (!conversation.current) {
      const created = await api(`/chat/${id}/conversations`, "POST", { title: text.slice(0, 200), response_language: reply });
      conversation.current = created.conversation_id;
    }
    const answer = await api(`/chat/conversations/${conversation.current}/messages`, "POST", {
      message: text,
      response_language: reply,
      generate_audio: aloud && !live,
      // A spoken conversation starts talking while the voice is still being made.
      stream_audio: aloud && live,
      voice_mode: aloud ? (voice ? "cloned" : "preset") : null,
      voice_profile_id: aloud && voice ? voice : null,
    });
    const turn: Turn = { id: answer.message_id, question: text, answer: answer.answer, status: answer.answer_status, sources: answer.sources, audioUrl: answer.audio?.audio_url ?? null, speechId: answer.speech_id ?? null };
    setTurns((t) => [...t, turn]);
    return turn;
  }

  async function submit(text: string) {
    if (!text.trim() || busy) return;
    setBusy(text.trim());
    setError("");
    setTimeout(() => end.current?.scrollIntoView({ behavior: "smooth", block: "end" }), 50);
    try {
      await send(text.trim(), null, speak);
      setQuestion("");
    } catch (e) {
      setError(message(e));
    }
    setBusy("");
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div className="flex justify-center"><Portrait id={id} name={profile.display_name} className="size-28 rounded-full ring-2 ring-gold/40" /></div>
      <PageHead eyebrow="Ask my grandparent" title="Ask about their life." sub="Some stories deserve to be heard more than once." />

      <div className="flex flex-col items-center gap-2">
        <button className="btn px-8 py-3.5 text-base" onClick={() => setTalking(true)}><AudioLines size={18} /> Talk with the archive</button>
        <p className="text-center text-xs text-sepia">A spoken, continuous conversation. Answers come only from memories you have approved.<br />This is an AI companion, not {profile.display_name}.</p>
      </div>

      <div className="flex flex-wrap items-center justify-center gap-3">
        <select className="field !w-auto" aria-label="Answer language" value={language} onChange={(e) => setLanguage(e.target.value)}>
          <option value="auto">Answer in my language</option>
          {LANGUAGES.map(([code, label]) => <option key={code} value={code}>Answer in {label}</option>)}
        </select>
        {voices.length > 0 && (
          <select className="field !w-auto" aria-label="Voice" value={voice} onChange={(e) => setVoice(e.target.value)}>
            <option value="">Storyteller voice</option>
            {voices.map((v) => <option key={v.voice_profile_id} value={v.voice_profile_id}>Cloned: {v.display_name}</option>)}
          </select>
        )}
        {turns.length > 0 && (
          <button className="btn-ghost" onClick={() => { conversation.current = ""; setTurns([]); }}><Plus size={14} /> New conversation</button>
        )}
      </div>

      <div className="space-y-6">
        {turns.map((t) => <Answer key={t.id} turn={t} open={openSources === t.id} onToggle={() => setOpenSources(openSources === t.id ? "" : t.id)} />)}
        {busy && !talking && (
          <div className="space-y-3">
            <p className="ml-auto w-fit max-w-[85%] rounded-3xl rounded-br-md bg-gold/15 px-4 py-2.5">{busy}</p>
            <p role="status" aria-label="Looking through their memories" className="flex w-fit gap-1.5 rounded-3xl bg-umber/70 px-5 py-4">
              {[0, 1, 2].map((i) => <motion.span key={i} className="size-2 rounded-full bg-amber" animate={{ y: [0, -6, 0] }} transition={{ repeat: Infinity, duration: 0.9, delay: i * 0.15 }} />)}
            </p>
          </div>
        )}
        <div ref={end} />
      </div>

      {!turns.length && !busy && (
        <div className="flex flex-wrap justify-center gap-2">
          {EXAMPLES.map((q) => <button key={q} className="btn-ghost" onClick={() => submit(q)}>{q}</button>)}
        </div>
      )}
      <ErrorNote text={error} />
      <form onSubmit={(e) => { e.preventDefault(); submit(question); }} className="panel flex flex-wrap items-center gap-3 !p-3">
        <input className="field min-w-0 flex-1" aria-label="Your question" placeholder="Or type a question…" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={2000} />
        <label className="flex items-center gap-2 text-xs text-sepia"><input type="checkbox" className="accent-amber" checked={speak} onChange={(e) => setSpeak(e.target.checked)} /> Read aloud</label>
        <button className="btn" disabled={!!busy || !question.trim()}><Send size={14} /> Ask</button>
      </form>

      <AnimatePresence>
        {talking && (
          <Converse
            profile={profile}
            turns={turns}
            ask={(text, spoken) => send(text, spoken, true, true)}
            onClose={() => setTalking(false)}
            onViewSources={() => {
              setTalking(false);
              const last = turns.at(-1);
              if (last) setOpenSources(last.id);
              setTimeout(() => end.current?.scrollIntoView({ block: "end" }), 100);
            }}
          />
        )}
      </AnimatePresence>
    </div>
  );
}
