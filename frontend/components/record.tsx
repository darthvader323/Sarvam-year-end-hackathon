"use client";

import { Check } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useState } from "react";
import { api, message, uploadRecording, waitForJob } from "@/lib/api";
import { copyFromStudio } from "@/lib/voice-copy";
import type { MemorySummary, Profile, Recording } from "@/lib/types";
import { Clip, Recorder } from "./recorder";
import { Busy, ErrorNote, PageHead, Portrait } from "./ui";

const PROMPTS = [
  { category: "childhood", en: "Tell us about your childhood.", hi: "अपने बचपन के बारे में बताइए।" },
  { category: "childhood", en: "What was your hometown like?", hi: "आपका गाँव या शहर कैसा था?" },
  { category: "family", en: "What is your favourite memory of your parents?", hi: "अपने माता-पिता की सबसे प्यारी याद कौन सी है?" },
  { category: "relationships", en: "How did you meet someone important in your life?", hi: "अपने जीवन के किसी ख़ास इंसान से आप कैसे मिले?" },
  { category: "life_lessons", en: "What is one lesson you want future generations to remember?", hi: "आने वाली पीढ़ियों को आप कौन सी एक सीख देना चाहेंगे?" },
];

const STEPS = ["Record", "Transcribe", "Approve transcript", "Review memories"];

type Draft = { recordingId: string; text: string; original: string };

export function Record({ profile, onDone }: { profile: Profile; onDone: () => void }) {
  const id = profile.profile_id;
  const hindi = profile.preferred_language.startsWith("hi");
  const [prompt, setPrompt] = useState(0);
  const [followUp, setFollowUp] = useState("");
  const [interview, setInterview] = useState<{ id: string; category: string } | null>(null);
  const [clip, setClip] = useState<Clip | null>(null);
  const [live, setLive] = useState(false);
  const [round, setRound] = useState(0);
  const [status, setStatus] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [found, setFound] = useState<MemorySummary[] | null>(null);
  const [error, setError] = useState("");
  const [recordings, setRecordings] = useState<Recording[]>([]);

  const question = followUp || PROMPTS[prompt][hindi ? "hi" : "en"];
  const step = found ? 3 : draft ? 2 : status ? 1 : 0;

  const refresh = useCallback(() => {
    api(`/recordings?profile_id=${id}`).then(setRecordings).catch((e) => setError(message(e)));
  }, [id]);
  useEffect(refresh, [refresh]);

  async function run(work: () => Promise<void>) {
    setError("");
    try {
      await work();
    } catch (e) {
      setError(message(e));
    }
    setStatus("");
    refresh();
  }

  /** Fetch the transcript (creating it first if needed) and open it for editing. */
  async function transcribe(recordingId: string, needed: boolean) {
    if (needed) {
      setStatus("Transcription queued…");
      const job = await api(`/recordings/${recordingId}/transcribe`, "POST", { mode: "transcribe", language_code: "unknown" });
      setStatus("Writing down what was said…");
      await waitForJob(job.job_id);
    }
    const t = await api(`/recordings/${recordingId}/transcript`);
    setDraft({ recordingId, text: t.verbatim_transcript, original: t.verbatim_transcript });
  }

  const save = () =>
    run(async () => {
      if (!clip) return;
      setFound(null);
      setStatus("Uploading the recording…");
      const category = PROMPTS[prompt].category;
      let interviewId = interview?.category === category ? interview.id : "";
      if (!interviewId) {
        const started = await api("/interviews", "POST", { profile_id: id, category, language: profile.preferred_language });
        interviewId = started.interview_id as string;
        setInterview({ id: interviewId, category });
      }
      const recordingId = await uploadRecording(clip.wav, {
        profile_id: id,
        title: question.slice(0, 200),
        recording_type: "interview",
        interview_id: interviewId,
        category,
        language_hint: profile.preferred_language,
        duration_seconds: Math.round(clip.seconds),
      });
      // In the background: a voice that cannot be copied must not look like a failed save.
      copyFromStudio(profile, clip.wav).catch(() => {});
      await transcribe(recordingId, true);
      setClip(null);
      setRound((r) => r + 1);
    });

  const approve = () =>
    run(async () => {
      if (!draft) return;
      const { recordingId, text, original } = draft;
      setStatus("Saving the transcript…");
      if (text.trim() !== original.trim()) await api(`/recordings/${recordingId}/transcript`, "POST", { text });
      const transcript = await api(`/recordings/${recordingId}/transcript`);
      setStatus("Finding the memories in this story…");
      const job = await api(`/recordings/${recordingId}/extract-memories`, "POST", { transcript_id: transcript.transcript_id });
      await waitForJob(job.job_id);
      const all = await api<MemorySummary[]>(`/memories?profile_id=${id}&limit=100`);
      setFound(all.filter((m) => m.source_recording_id === recordingId));
      setDraft(null);
      if (interview) {
        setStatus("Thinking of the next question…");
        // A failed follow-up question must not look like a failed save.
        await api(`/interviews/${interview.id}/next-question`, "POST", {
          latest_response: text.slice(0, 5000),
          language: profile.preferred_language,
          recording_id: recordingId,
        }).then((next) => setFollowUp(next.question)).catch(() => {});
      }
    });

  const review = (memoryId: string, verification_status: "verified" | "rejected") =>
    run(async () => {
      await api(`/memories/${memoryId}/verify`, "POST", { reviewed: true, verification_status });
      setFound((list) => list?.map((m) => (m.memory_id === memoryId ? { ...m, verification_status } : m)) ?? null);
    });

  return (
    <div className="relative mx-auto max-w-2xl space-y-8">
      {/* The room warms and breathes while someone is speaking. */}
      <motion.div aria-hidden className="pointer-events-none fixed inset-0 -z-10 bg-[radial-gradient(50%_40%_at_50%_45%,rgb(248_166_142/0.22),transparent)]" animate={live ? { opacity: [0.4, 1, 0.4] } : { opacity: 0 }} transition={live ? { duration: 3.2, repeat: Infinity } : { duration: 0.6 }} />

      <PageHead eyebrow="Memory studio" title="Let's begin with a story." sub="There is no perfect way to tell a story. Just speak, and we'll preserve it." />

      <ol className="flex flex-wrap justify-center gap-2" aria-label="Progress">
        {STEPS.map((label, i) => (
          <li key={label} aria-current={i === step ? "step" : undefined} className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-xs ${i === step ? "bg-gold/20 text-gold" : i < step ? "text-gold/70" : "text-sepia/60"}`}>
            {i < step && <Check size={12} />} {label}
          </li>
        ))}
      </ol>

      <div className="flex justify-center">
        <Portrait id={id} name={profile.display_name} className={`size-36 rounded-full ring-2 transition-shadow duration-700 ${live ? "shadow-[0_0_60px_rgb(248_166_142/0.55)] ring-amber" : "ring-gold/30"}`} />
      </div>

      <div className="space-y-4 text-center">
        <p className="eyebrow">{followUp ? "Follow-up question" : "Ask them"}</p>
        <AnimatePresence mode="wait">
          <motion.p key={question} className="font-serif text-3xl leading-snug" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>{question}</motion.p>
        </AnimatePresence>
        <div className="flex flex-wrap justify-center gap-2">
          {PROMPTS.map((p, i) => (
            <button key={p.en} disabled={!!status || live} onClick={() => { setPrompt(i); setFollowUp(""); }} className={`cursor-pointer rounded-full px-3 py-1.5 text-xs transition ${i === prompt && !followUp ? "bg-gold/25 text-gold" : "text-sepia ring-1 ring-line hover:text-ivory"}`}>
              {p[hindi ? "hi" : "en"]}
            </button>
          ))}
        </div>
      </div>

      {!draft && (
        <div className="space-y-4">
          <Recorder key={round} onClip={setClip} onState={(s) => setLive(s === "recording")} disabled={!!status} />
          {clip && !status && (
            <div className="space-y-2">
              <button className="btn mx-auto flex" onClick={save}>Save this story</button>
              {!profile.consents?.some((c) => c.consent_type === "voice_cloning" && !c.granted && c.revoked_at) && (
                <p className="mx-auto max-w-md text-center text-xs text-sepia">
                  Saving also gives permission to copy {profile.display_name}&rsquo;s voice from it, so you can talk with them in Keepsakes. Save only if they agree. You can switch this off in Settings.
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {draft && !status && (
        <motion.div className="panel space-y-3" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}>
          <h3 className="text-2xl">The transcript</h3>
          <p className="text-sm text-sepia">Correct any names or words. Your original recording stays exactly as it was.</p>
          <textarea className="field min-h-44 font-serif !text-lg leading-relaxed" aria-label="Transcript" value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} />
          <div className="flex flex-wrap gap-2">
            <button className="btn" disabled={!draft.text.trim()} onClick={approve}>Approve transcript</button>
            <button className="btn-ghost" onClick={() => setDraft(null)}>Later</button>
          </div>
        </motion.div>
      )}

      {status && <div className="flex justify-center"><Busy text={status} /></div>}
      <ErrorNote text={error} />

      {found && (
        <div className="space-y-3">
          <h3 className="text-center text-2xl">{found.length ? "What we found" : "No new memories were found in that recording."}</h3>
          {found.length > 0 && <p className="text-center text-sm text-sepia">Only approved memories are used in answers.</p>}
          {found.map((m, i) => (
            <motion.div key={m.memory_id} className="panel space-y-3" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.12 }}>
              <h4 className="font-serif text-xl">{m.title}</h4>
              <p className="text-sm text-sepia">{m.summary}</p>
              {m.verification_status === "needs_review" ? (
                <div className="flex gap-2">
                  <button className="btn" onClick={() => review(m.memory_id, "verified")}>Approve</button>
                  <button className="btn-ghost" onClick={() => review(m.memory_id, "rejected")}>Reject</button>
                </div>
              ) : (
                <p className="chip">{m.verification_status === "verified" ? "Approved" : "Rejected"}</p>
              )}
            </motion.div>
          ))}
          <button className="btn-ghost mx-auto flex" onClick={onDone}>Open the archive</button>
        </div>
      )}

      {recordings.some((r) => r.recording_type !== "voice_sample" && ["uploaded", "transcribed", "failed"].includes(r.status)) && (
        <div className="panel">
          <h3 className="text-xl">Unfinished recordings</h3>
          <ul className="divide-y divide-line">
            {recordings.filter((r) => r.recording_type !== "voice_sample" && ["uploaded", "transcribed", "failed"].includes(r.status)).map((r) => (
              <li key={r.recording_id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                <span>{r.title ?? "Story"} <span className="chip">{r.status}</span></span>
                <button className="btn-ghost" disabled={!!status || !!draft} onClick={() => run(() => transcribe(r.recording_id, r.status !== "transcribed"))}>Continue</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
