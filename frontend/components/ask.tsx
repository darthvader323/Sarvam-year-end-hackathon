"use client";

import { ChevronDown, Plus, Send } from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { api, LANGUAGES, message, replyLanguage } from "@/lib/api";
import type { Profile, Source, Turn, Voice } from "@/lib/types";
import { ErrorNote } from "./ui";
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
  const [recording, setRecording] = useState<{ title: string | null; recording_type: string; created_at: string } | null>(null);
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
        {recording?.recording_type === "document" ? `Document: ${recording.title ?? "Untitled"}` : recording ? `Recording: ${recording.title ?? "Story"} · ${new Date(recording.created_at).toLocaleDateString()}` : "Recording"}
        {source.start_seconds != null && ` · from ${at(source.start_seconds)}`}
      </p>
      {url ? (
        <div className="mt-3"><WavePlayer src={url} start={source.start_seconds} autoPlay ai={false} /></div>
      ) : source.recording_id && recording && recording.recording_type !== "document" && (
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
        <p className="font-serif text-lg leading-relaxed">{turn.answer}</p>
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
  const [openSources, setOpenSources] = useState("");
  const [error, setError] = useState("");
  const conversation = useRef("");
  const list = useRef<HTMLDivElement>(null);
  const toLatest = () => setTimeout(() => list.current?.scrollTo({ top: list.current.scrollHeight, behavior: "smooth" }), 80);

  // Keep the newest message in view.
  useEffect(() => { toLatest(); }, [turns.length, busy]);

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

  async function send(text: string) {
    // "Auto" answers in the language of the question.
    const reply = language !== "auto" ? language : replyLanguage(text, null);
    if (!conversation.current) {
      const created = await api(`/chat/${id}/conversations`, "POST", { title: text.slice(0, 200), response_language: reply });
      conversation.current = created.conversation_id;
    }
    const answer = await api(`/chat/conversations/${conversation.current}/messages`, "POST", {
      message: text,
      response_language: reply,
      generate_audio: speak,
      voice_mode: speak ? (voice ? "cloned" : "preset") : null,
      voice_profile_id: speak && voice ? voice : null,
    });
    const turn: Turn = { id: answer.message_id, question: text, answer: answer.answer, status: answer.answer_status, sources: answer.sources, audioUrl: answer.audio?.audio_url ?? null };
    setTurns((t) => [...t, turn]);
  }

  async function submit(text: string) {
    if (!text.trim() || busy) return;
    setBusy(text.trim());
    setError("");
    try {
      await send(text.trim());
      setQuestion("");
    } catch (e) {
      setError(message(e));
    }
    setBusy("");
  }

  return (
    // The conversation scrolls inside its own box, so the controls and the question box never leave the screen.
    <div className="mx-auto flex h-[calc(100svh-13rem)] min-h-96 max-w-2xl flex-col gap-2 max-sm:h-[calc(100svh-17.5rem)]">
      <div className="flex flex-wrap items-center justify-center gap-2">
        <select className="field !w-auto !py-1.5 !text-xs" aria-label="Answer language" value={language} onChange={(e) => setLanguage(e.target.value)}>
          <option value="auto">Answer in my language</option>
          {LANGUAGES.map(([code, label]) => <option key={code} value={code}>Answer in {label}</option>)}
        </select>
        {voices.length > 0 && (
          <select className="field !w-auto !py-1.5 !text-xs" aria-label="Voice" value={voice} onChange={(e) => setVoice(e.target.value)}>
            <option value="">Storyteller voice</option>
            {voices.map((v) => <option key={v.voice_profile_id} value={v.voice_profile_id}>Cloned: {v.display_name}</option>)}
          </select>
        )}
        {turns.length > 0 && (
          <button className="btn-ghost !size-9 !p-0" aria-label="New conversation" title="New conversation" onClick={() => { conversation.current = ""; setTurns([]); }}><Plus size={14} /></button>
        )}
      </div>

      <div ref={list} role="log" aria-label="Conversation" className="min-h-0 flex-1 space-y-4 overflow-y-auto px-1 py-2">
        {!turns.length && !busy && (
          <div className="flex min-h-full flex-col items-center justify-center gap-3 text-center">
            <p className="font-serif text-2xl text-sepia">Ask about their life.</p>
            <div className="flex flex-wrap justify-center gap-2">
              {EXAMPLES.map((q) => <button key={q} className="btn-ghost text-xs" onClick={() => submit(q)}>{q}</button>)}
            </div>
          </div>
        )}
        {turns.map((t) => <Answer key={t.id} turn={t} open={openSources === t.id} onToggle={() => setOpenSources(openSources === t.id ? "" : t.id)} />)}
        {busy && (
          <div className="space-y-3">
            <p className="ml-auto w-fit max-w-[85%] rounded-3xl rounded-br-md bg-gold/15 px-4 py-2.5">{busy}</p>
            <p role="status" aria-label="Looking through their memories" className="flex w-fit gap-1.5 rounded-3xl bg-umber/70 px-5 py-4">
              {[0, 1, 2].map((i) => <motion.span key={i} className="size-2 rounded-full bg-amber" animate={{ y: [0, -6, 0] }} transition={{ repeat: Infinity, duration: 0.9, delay: i * 0.15 }} />)}
            </p>
          </div>
        )}
      </div>

      <ErrorNote text={error} />
      <form onSubmit={(e) => { e.preventDefault(); submit(question); }} className="panel flex items-center gap-2 !p-2">
        <input className="field min-w-0 flex-1" aria-label="Your question" placeholder="Type a question…" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={2000} />
        <label className="flex items-center gap-1.5 text-xs text-sepia" title="Read answers aloud"><input type="checkbox" className="accent-amber" checked={speak} onChange={(e) => setSpeak(e.target.checked)} /> <span className="max-sm:sr-only">Read aloud</span></label>
        <button className="btn" disabled={!!busy || !question.trim()} aria-label="Ask"><Send size={14} /> <span className="max-sm:hidden">Ask</span></button>
      </form>
      <p className="text-center text-[11px] text-sepia">Answers come only from approved memories. This is an AI companion, not {profile.display_name}.</p>

    </div>
  );
}
