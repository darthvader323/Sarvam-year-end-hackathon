"use client";

import { Check, MessagesSquare } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, message, uploadRecording, waitForJob } from "@/lib/api";
import { copyFromStudio } from "@/lib/voice-copy";
import { Documents } from "./documents";
import type { InterviewCategory, MemorySummary, Profile, Recording } from "@/lib/types";
import { InterviewReview, type Answer } from "./interview-review";
import { LiveInterview, type LiveTurnResult } from "./live-interview";
import { pretty } from "./memories";
import { Clip, Recorder } from "./recorder";
import { Busy, ConfirmDialog, ErrorNote, PageHead } from "./ui";

const STEPS = ["Record", "Transcribe", "Approve transcript", "Review memories"];

type Draft = { recordingId: string; text: string; original: string };

export function Record({ profile, startTopic, onDone }: { profile: Profile; startTopic?: string; onDone: () => void }) {
  const id = profile.profile_id;
  const hindi = profile.preferred_language.startsWith("hi");
  const [topics, setTopics] = useState<InterviewCategory[]>([]);
  const [prompt, setPrompt] = useState(0);
  const [followUp, setFollowUp] = useState("");
  const [interview, setInterview] = useState<{ id: string; category: string } | null>(null);
  const [manualLanguage, setManualLanguage] = useState(profile.preferred_language);
  const [pendingRejectId, setPendingRejectId] = useState<string | null>(null);
  const [clip, setClip] = useState<Clip | null>(null);
  const [live, setLive] = useState(false);
  const [round, setRound] = useState(0);
  const [status, setStatus] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [found, setFound] = useState<MemorySummary[] | null>(null);
  const [error, setError] = useState("");
  const [recordings, setRecordings] = useState<Recording[]>([]);

  const [talking, setTalking] = useState<{ id: string; category: string; question: string } | null>(null);
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [reviewing, setReviewing] = useState(false);
  const audioCache = useRef(new Map<string, string>());

  const extracting = answers.filter((a) => a.state === "finding").length;
  const topic = topics[prompt];
  const question = followUp || (topic ? (topic.starter_question || (hindi ? topic.starter_question_hi : topic.starter_question_en)) : "");

  useEffect(() => {
    setManualLanguage(profile.preferred_language);
  }, [profile.preferred_language]);

  useEffect(() => {
    api<InterviewCategory[]>(`/interviews/categories?language=${encodeURIComponent(profile.preferred_language)}`)
      .then((list) => {
        setTopics(list);
        setPrompt(Math.max(0, list.findIndex((t) => t.id === startTopic)));
      })
      .catch((e) => setError(message(e)));
  }, [startTopic, profile.preferred_language]);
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
      if (!clip || !topic) return;
      setFound(null);
      setStatus("Uploading the recording…");
      const category = topic.id;
      let interviewId = interview?.category === category ? interview.id : "";
      let activeLanguage = interview?.category === category ? manualLanguage : profile.preferred_language;
      if (!interviewId) {
        const started = await api("/interviews", "POST", { profile_id: id, category, language: profile.preferred_language });
        interviewId = started.interview_id as string;
        activeLanguage = profile.preferred_language;
        setInterview({ id: interviewId, category });
        setManualLanguage(activeLanguage);
      }
      const recordingId = await uploadRecording(clip.wav, {
        profile_id: id,
        title: question.slice(0, 200),
        recording_type: "interview",
        interview_id: interviewId,
        category,
        language_hint: activeLanguage,
        duration_seconds: clip.seconds == null ? undefined : Math.round(clip.seconds),
      }, clip.mimeType);
      // In the background: a voice that cannot be copied must not look like a failed save.
      if (clip.mimeType === "audio/wav") copyFromStudio(profile, clip.wav).catch(() => {});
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
        await api<{ question: string; language?: string; language_switched?: boolean }>(`/interviews/${interview.id}/next-question`, "POST", {
          latest_response: text.slice(0, 5000),
          language: manualLanguage,
          recording_id: recordingId,
        }).then((next) => {
          setFollowUp(next.question);
          if (next.language) setManualLanguage(next.language);
        }).catch(() => {});
      }
    });

  const startInterview = () =>
    run(async () => {
      if (!topic) return;
      setFound(null);
      setClip(null);
      setStatus("Starting the interview…");
      const category = topic.id;
      const started = await api("/interviews", "POST", { profile_id: id, category, language: profile.preferred_language, question });
      setAnswers([]);
      setReviewing(false);
      setTalking({ id: started.interview_id, category, question: started.current_question.text });
    });

  const mark = (recordingId: string, change: Partial<Answer>) => setAnswers((list) => list.map((a) => (a.recordingId === recordingId ? { ...a, ...change } : a)));

  /** Look for memories in an answer. Ones found earlier for it are replaced, not doubled. */
  async function findMemories(recordingId: string, transcriptId: string) {
    const old = new Set((found ?? []).filter((m) => m.source_recording_id === recordingId).map((m) => m.memory_id));
    mark(recordingId, { state: "finding" });
    try {
      const job = await api(`/recordings/${recordingId}/extract-memories`, "POST", { transcript_id: transcriptId });
      await waitForJob(job.job_id);
      const all = await api<MemorySummary[]>(`/memories?profile_id=${id}&limit=100`);
      const fresh = all.filter((m) => m.source_recording_id === recordingId && !old.has(m.memory_id));
      // Only an owner may delete; for anyone else the earlier ones stay in the Archive to reject.
      await Promise.all([...old].map((memoryId) => api(`/memories/${memoryId}`, "DELETE").catch(() => {})));
      setFound((list) => [...(list ?? []).filter((m) => m.source_recording_id !== recordingId), ...fresh]);
      mark(recordingId, { state: "ready" });
    } catch (e) {
      mark(recordingId, { state: "failed" });
      setError(`An answer is saved, but its memories were not found: ${message(e)}`);
    }
    refresh();
  }

  function addAnswer({ recordingId, transcriptId, question: asked, text }: LiveTurnResult) {
    setAnswers((list) => [...list, { recordingId, transcriptId, question: asked, saved: text, text, state: "finding" }]);
    findMemories(recordingId, transcriptId);
  }

  async function redo({ recordingId, transcriptId, saved, text }: Answer) {
    let latest = transcriptId;
    if (text.trim() !== saved.trim()) {
      mark(recordingId, { state: "finding" });
      try {
        await api(`/recordings/${recordingId}/transcript`, "POST", { text });
        latest = (await api(`/recordings/${recordingId}/transcript`)).transcript_id;
      } catch (e) {
        mark(recordingId, { state: "ready" });
        throw e;
      }
      mark(recordingId, { saved: text, transcriptId: latest });
    }
    await findMemories(recordingId, latest);
  }

  function finishInterview() {
    if (!talking) return;
    api(`/interviews/${talking.id}/complete`, "POST").catch((e) => setError(message(e)));
    setTalking(null);
    setReviewing(answers.length > 0);
    refresh();
  }

  // Only an owner can give permission to copy a voice, or delete a recording.
  const owner = profile.role === "owner";
  const mayCopyVoice = owner && !profile.consents?.some((c) => c.consent_type === "voice_cloning" && !c.granted && c.revoked_at);

  if (talking) {
    return (
      <div className="space-y-3">
        <ErrorNote text={error} />
        <LiveInterview profile={profile} category={talking.category} topic={pretty(talking.category)} initialQuestion={talking.question} initialLanguage={profile.preferred_language} interviewId={talking.id} turnsCount={answers.length} extractingCount={extracting} memoriesCount={found?.length ?? 0} audioCache={audioCache} onTurnSaved={addAnswer} onFinish={finishInterview} />
      </div>
    );
  }

  const unfinished = extracting ? [] : recordings.filter((r) => r.recording_type !== "voice_sample" && ["uploaded", "transcribed", "failed"].includes(r.status));

  /** Throw a recording away, for one that came out wrong. */
  const reject = (recordingId: string) => setPendingRejectId(recordingId);

  const confirmReject = () => {
    if (!pendingRejectId) return;
    const recordingId = pendingRejectId;
    run(async () => {
      setStatus("Deleting the recording…");
      try {
        const job = await api(`/recordings/${recordingId}`, "DELETE");
        await waitForJob(job.job_id);
        setDraft((d) => (d?.recordingId === recordingId ? null : d));
      } finally {
        setPendingRejectId(null);
      }
    });
  };

  const review = (memoryId: string, verification_status: "verified" | "rejected") =>
    run(async () => {
      await api(`/memories/${memoryId}/verify`, "POST", { reviewed: true, verification_status });
      setFound((list) => list?.map((m) => (m.memory_id === memoryId ? { ...m, verification_status } : m)) ?? null);
    });

  if (reviewing) {
    return (
      <div className="space-y-3">
        <ErrorNote text={error} />
        <InterviewReview answers={answers} memories={found ?? []} onEdit={(recordingId, text) => mark(recordingId, { text })} onRedo={redo} onReview={review} onClose={() => { setReviewing(false); setFound(null); setAnswers([]); }} onDone={onDone} />
      </div>
    );
  }

  return (
    // Wide screens: the story on the left, the microphone beside it. Phones: one column, microphone second.
    <div className="relative grid gap-x-10 gap-y-5 lg:grid-cols-[5fr_7fr] lg:content-start">
      {/* The room warms and breathes while someone is speaking. */}
      <motion.div aria-hidden className="pointer-events-none fixed inset-0 -z-10 bg-[radial-gradient(50%_40%_at_50%_45%,rgb(248_166_142/0.22),transparent)]" animate={live ? { opacity: [0.4, 1, 0.4] } : { opacity: 0 }} transition={live ? { duration: 3.2, repeat: Infinity } : { duration: 0.6 }} />
      <div className="space-y-4">
      <PageHead side eyebrow="Memory studio" title="Let's begin with a story." sub="There is no perfect way to tell a story. Just speak, and we'll preserve it." />
      <ol className="flex flex-wrap justify-center gap-1 lg:justify-start" aria-label="Progress">
        {STEPS.map((label, i) => (
          <li key={label} aria-current={i === step ? "step" : undefined} className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-xs ${i === step ? "bg-gold/20 text-gold" : i < step ? "text-gold/70" : "text-sepia/60"}`}>
            {i < step && <Check size={12} />} {label}
          </li>
        ))}
      </ol>
      <div className="flex justify-center lg:justify-start">
        <Documents profile={profile} onChange={refresh} />
      </div>
      </div>
      <div className="min-w-0 space-y-4 lg:col-start-2 lg:row-span-2 lg:row-start-1">
      <div className="space-y-3 text-center">
        <p className="eyebrow">{followUp ? "Follow-up question" : "Ask them"}</p>
        <AnimatePresence mode="wait">
          <motion.p key={question} className="font-serif text-2xl leading-snug" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>{question}</motion.p>
        </AnimatePresence>
        <div className="flex flex-wrap justify-center gap-2">
          {topics.map((t, i) => (
            <button key={t.id} title={t.description} aria-pressed={i === prompt && !followUp} disabled={!!status || live} onClick={() => { setPrompt(i); setFollowUp(""); setManualLanguage(profile.preferred_language); }} className={`cursor-pointer rounded-full px-3 py-1.5 text-xs transition ${i === prompt && !followUp ? "bg-gold/25 text-gold" : "text-sepia ring-1 ring-line hover:text-ivory"}`}>
              {t.name}
            </button>
          ))}
        </div>
      </div>

      {!draft && (
        <div className="space-y-4">
          <Recorder key={round} onClip={setClip} onState={(s) => setLive(s === "recording")} disabled={!!status} />
          {clip && !status && (
            <div className="space-y-2">
              <button className="btn mx-auto flex" disabled={!topic} onClick={save}>Save this story</button>
              {mayCopyVoice && (
                <p className="mx-auto max-w-md text-center text-xs text-sepia">
                  Saving also gives permission to copy {profile.display_name}&rsquo;s voice from it, so you can talk with them in Talk. Save only if they agree. You can switch this off in Settings.
                </p>
              )}
            </div>
          )}
          {!clip && !live && !status && (
            <div className="space-y-2 text-center">
              <button className="btn mx-auto flex" disabled={!topic} onClick={startInterview}><MessagesSquare size={15} /> Interview with follow-up questions</button>
              <p className="mx-auto max-w-md text-xs text-sepia">
                Hands-free: the question is read aloud and each answer gets a follow-up.
                {mayCopyVoice && <> Starting allows copying {profile.display_name}&rsquo;s voice; start only if they agree.</>}
              </p>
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
            {owner && <button className="btn-ghost !text-red-600" onClick={() => reject(draft.recordingId)}>Reject</button>}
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

      </div>
      <div className="space-y-4 lg:col-start-1 lg:row-start-2">
      {unfinished.length > 0 && (
        <div className="panel">
          <h3 className="text-xl">Unfinished recordings</h3>
          <ul className="divide-y divide-line">
            {unfinished.map((r) => (
              <li key={r.recording_id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                <span>{r.title ?? "Story"} <span className="chip">{r.status}</span></span>
                <span className="flex gap-2">
                  <button className="btn-ghost" disabled={!!status || !!draft} onClick={() => run(() => transcribe(r.recording_id, r.status !== "transcribed"))}>Continue</button>
                  {owner && <button className="btn-ghost !text-red-600" disabled={!!status || !!draft} onClick={() => reject(r.recording_id)}>Reject</button>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      </div>
      <ConfirmDialog
        open={!!pendingRejectId}
        title="Reject this recording?"
        message="Its audio and transcript are deleted for good. A voice already copied from it stays until you remove it in Settings."
        confirmLabel="Reject recording"
        danger
        busy={status === "Deleting the recording…"}
        onClose={() => setPendingRejectId(null)}
        onConfirm={confirmReject}
      />
    </div>
  );
}
