"use client";

import { Check, Play, RotateCcw } from "lucide-react";
import { useState } from "react";
import { api, message } from "@/lib/api";
import type { MemorySummary } from "@/lib/types";
import { Busy, ErrorNote } from "./ui";
import { WavePlayer } from "./wave-player";

export type Answer = {
  recordingId: string;
  transcriptId: string;
  question: string;
  /** What is saved, and what is in the box. */
  saved: string;
  text: string;
  state: "finding" | "ready" | "failed";
};

/** After a hands-free interview: listen back, correct what was heard, and approve the memories. */
export function InterviewReview({
  answers,
  memories,
  onEdit,
  onRedo,
  onReview,
  onClose,
  onDone,
}: {
  answers: Answer[];
  memories: MemorySummary[];
  onEdit: (recordingId: string, text: string) => void;
  onRedo: (answer: Answer) => Promise<void>;
  onReview: (memoryId: string, status: "verified" | "rejected") => Promise<void>;
  onClose: () => void;
  onDone: () => void;
}) {
  const [audio, setAudio] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [approving, setApproving] = useState(false);
  const pending = memories.filter((m) => m.verification_status === "needs_review");

  async function listen(recordingId: string) {
    try {
      const { audio_url } = await api(`/recordings/${recordingId}/audio-url`);
      setAudio((a) => ({ ...a, [recordingId]: audio_url }));
    } catch (e) {
      setError(message(e));
    }
  }

  async function approveAll() {
    setApproving(true);
    for (const m of pending) await onReview(m.memory_id, "verified");
    setApproving(false);
  }

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-3xl">Check the interview</h2>
          <p className="text-sm text-sepia">Fix any misheard words, then approve the memories to keep.</p>
        </div>
        {pending.length > 0 && (
          <button className="btn" disabled={approving} onClick={approveAll}><Check size={15} /> Approve all ({pending.length})</button>
        )}
      </div>
      <ErrorNote text={error} />

      {answers.map((a) => {
        const changed = a.text.trim() !== a.saved.trim();
        return (
          <div key={a.recordingId} className="panel space-y-3">
            <p className="font-serif text-xl leading-snug">{a.question}</p>
            {audio[a.recordingId] ? (
              <WavePlayer src={audio[a.recordingId]} ai={false} autoPlay />
            ) : (
              <button className="btn-ghost" onClick={() => listen(a.recordingId)}><Play size={14} /> Play the answer</button>
            )}
            <textarea className="field min-h-20 font-serif !text-base leading-relaxed" aria-label={`What was said: ${a.question}`} value={a.text} disabled={a.state === "finding"} onChange={(e) => onEdit(a.recordingId, e.target.value)} />
            {a.state === "finding" ? (
              <Busy text="Finding the memories in this answer…" />
            ) : (
              (changed || a.state === "failed") && (
                <button className="btn-ghost" disabled={!a.text.trim()} onClick={() => onRedo(a).catch((e) => setError(message(e)))}>
                  <RotateCcw size={14} /> {changed ? "Save and redo memories" : "Try finding memories again"}
                </button>
              )
            )}
            {memories.filter((m) => m.source_recording_id === a.recordingId).map((m) => (
              <div key={m.memory_id} className="space-y-2 rounded-2xl bg-white/80 p-3 ring-1 ring-black/10">
                <h4 className="font-serif text-lg leading-tight">{m.title}</h4>
                <p className="text-sm text-sepia">{m.summary}</p>
                {m.verification_status === "needs_review" ? (
                  <div className="flex gap-2">
                    <button className="btn" onClick={() => onReview(m.memory_id, "verified")}>Approve</button>
                    <button className="btn-ghost" onClick={() => onReview(m.memory_id, "rejected")}>Reject</button>
                  </div>
                ) : (
                  <p className="chip">{m.verification_status === "verified" ? "Approved" : "Rejected"}</p>
                )}
              </div>
            ))}
            {a.state === "ready" && !changed && !memories.some((m) => m.source_recording_id === a.recordingId) && (
              <p className="text-sm text-sepia">No memories were found in this answer.</p>
            )}
          </div>
        );
      })}

      <div className="flex flex-wrap justify-center gap-2">
        <button className="btn" onClick={onDone}>Open the archive</button>
        <button className="btn-ghost" onClick={onClose}>Back to the Studio</button>
      </div>
    </div>
  );
}
