"use client";

import {
  Check,
  CheckCircle2,
  Loader2,
  MessageSquareText,
  Mic,
  Play,
  RotateCcw,
  Upload,
  Volume2,
  VolumeX,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, message, narrate, uploadRecording, waitForJob } from "@/lib/api";
import { copyFromStudio } from "@/lib/voice-copy";
import type {
  InterviewCategory,
  InterviewDetail,
  MemorySummary,
  Profile,
  Recording,
} from "@/lib/types";
import { LiveInterview, type LiveTurnResult } from "./live-interview";
import { Clip, Recorder } from "./recorder";
import { Busy, ErrorNote, PageHead, Portrait, Skeleton } from "./ui";
import { WavePlayer } from "./wave-player";

const STEPS = ["Choose topic", "Guided interview", "Review & approve"];

type ExtractStatus = "queued" | "extracting" | "ready" | "failed";

type SessionTurn = {
  recordingId: string;
  question: string;
  isFollowUp: boolean;
  transcriptId: string;
  text: string;
  original: string;
  savingTranscript?: boolean;
  transcriptSaved?: boolean;
  transcriptError?: string;
  extractStatus: ExtractStatus;
  extractError?: string;
  audioUrl?: string;
  audioBusy?: boolean;
};

type PendingFollowUp = {
  interviewId: string;
  text: string;
  recordingId: string;
};

export function Record({ profile, onDone }: { profile: Profile; onDone: () => void }) {
  const id = profile.profile_id;
  const hindi = profile.preferred_language.startsWith("hi");

  const [categories, setCategories] = useState<InterviewCategory[]>([]);
  const [categoriesError, setCategoriesError] = useState("");
  const [selectedCategoryId, setSelectedCategoryId] = useState("");

  const [interview, setInterview] = useState<InterviewDetail | null>(null);
  const [sessionTurns, setSessionTurns] = useState<SessionTurn[]>([]);
  const [sessionMemories, setSessionMemories] = useState<MemorySummary[]>([]);
  const [mode, setMode] = useState<"idle" | "live" | "interview" | "review">("idle");

  const [followUp, setFollowUp] = useState("");
  const [followUpError, setFollowUpError] = useState("");
  const [followUpRetrying, setFollowUpRetrying] = useState(false);
  const [pendingFollowUp, setPendingFollowUp] = useState<PendingFollowUp | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [showThread, setShowThread] = useState(false);

  // Default ON so elders hear every question & follow-up automatically without extra clicks.
  const [readAloud, setReadAloud] = useState(true);
  const [questionAudioUrl, setQuestionAudioUrl] = useState("");
  const [questionAudioBusy, setQuestionAudioBusy] = useState(false);
  const [questionAudioError, setQuestionAudioError] = useState("");
  const [questionAutoPlay, setQuestionAutoPlay] = useState(false);
  const audioCache = useRef(new Map<string, string>());
  const pendingAutoSpeak = useRef<string | null>(null);
  const mounted = useRef(true);

  const [clip, setClip] = useState<Clip | null>(null);
  const [live, setLive] = useState(false);
  const [round, setRound] = useState(0);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [recordings, setRecordings] = useState<Recording[]>([]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const selectedCategory =
    categories.find((c) => c.id === selectedCategoryId) ?? categories[0] ?? null;
  const starterQuestion = selectedCategory
    ? hindi
      ? selectedCategory.starter_question_hi
      : selectedCategory.starter_question_en
    : "";
  const question = followUp || starterQuestion;
  const step = mode === "review" ? 2 : mode === "live" || mode === "interview" ? 1 : 0;

  const extractingCount = sessionTurns.filter(
    (t) => t.extractStatus === "queued" || t.extractStatus === "extracting",
  ).length;
  const failedExtractCount = sessionTurns.filter((t) => t.extractStatus === "failed").length;
  const pendingReviewCount = sessionMemories.filter(
    (m) => m.verification_status === "needs_review",
  ).length;

  // Load all 10 interview categories from backend.
  useEffect(() => {
    let active = true;
    api<InterviewCategory[]>("/interviews/categories")
      .then((list) => {
        if (!active) return;
        setCategories(list);
        if (list.length > 0) setSelectedCategoryId((prev) => prev || list[0].id);
      })
      .catch((e) => {
        if (active) setCategoriesError(message(e));
      });
    return () => {
      active = false;
    };
  }, []);

  const refreshRecordings = useCallback(() => {
    api<Recording[]>(`/recordings?profile_id=${id}`)
      .then((list) => {
        if (mounted.current) setRecordings(list);
      })
      .catch((e) => {
        if (mounted.current) setError(message(e));
      });
  }, [id]);
  useEffect(refreshRecordings, [refreshRecordings]);

  const loadInterview = useCallback(async (interviewId: string) => {
    try {
      const detail = await api<InterviewDetail>(`/interviews/${interviewId}`);
      if (mounted.current) setInterview(detail);
      return detail;
    } catch (e) {
      if (mounted.current) {
        setFollowUpError(`Could not refresh interview history: ${message(e)}`);
      }
      return null;
    }
  }, []);

  const speakQuestion = useCallback(
    async (text: string, autoPlay = true) => {
      if (!text.trim()) return;
      const key = `${text}:${profile.preferred_language}`;
      const cached = audioCache.current.get(key);
      if (cached) {
        setQuestionAudioError("");
        setQuestionAutoPlay(autoPlay);
        setQuestionAudioUrl(cached);
        return;
      }
      setQuestionAudioBusy(true);
      setQuestionAudioError("");
      try {
        const url = await narrate({
          profile_id: id,
          memory_id: null,
          text,
          language: profile.preferred_language,
          speaker_type: "preset",
          style: "warm",
        });
        if (!mounted.current) return;
        audioCache.current.set(key, url);
        setQuestionAutoPlay(autoPlay);
        setQuestionAudioUrl(url);
      } catch (e) {
        if (mounted.current) {
          setQuestionAudioError(`Could not read question aloud: ${message(e)}`);
        }
      } finally {
        if (mounted.current) setQuestionAudioBusy(false);
      }
    },
    [id, profile.preferred_language],
  );

  // Sync cached player when the active question changes, and auto-read new questions when requested.
  useEffect(() => {
    const key = `${question}:${profile.preferred_language}`;
    const shouldAutoSpeak = pendingAutoSpeak.current === question;
    if (shouldAutoSpeak) pendingAutoSpeak.current = null;

    const cached = audioCache.current.get(key) ?? "";
    setQuestionAudioUrl(cached);
    setQuestionAudioError("");
    setQuestionAutoPlay(shouldAutoSpeak && !!cached);
    if (shouldAutoSpeak && !cached && question) {
      speakQuestion(question, true);
    }
  }, [question, profile.preferred_language, speakQuestion]);

  const mergeMemoriesForRecording = useCallback(
    async (recordingId: string) => {
      const all = await api<MemorySummary[]>(`/memories?profile_id=${id}&limit=100`);
      const fresh = all.filter((m) => m.source_recording_id === recordingId);
      if (!mounted.current) return;
      setSessionMemories((prev) => {
        const others = prev.filter((m) => m.source_recording_id !== recordingId);
        return [...others, ...fresh];
      });
    },
    [id],
  );

  // Run memory extraction in the background so the elder can keep answering immediately.
  const startBackgroundExtraction = useCallback(
    (recordingId: string, transcriptId: string) => {
      setSessionTurns((prev) =>
        prev.map((t) =>
          t.recordingId === recordingId
            ? { ...t, transcriptId, extractStatus: "extracting", extractError: undefined }
            : t,
        ),
      );
      (async () => {
        try {
          const job = await api<{ job_id: string }>(
            `/recordings/${recordingId}/extract-memories`,
            "POST",
            { transcript_id: transcriptId },
          );
          await waitForJob(job.job_id);
          await mergeMemoriesForRecording(recordingId);
          if (!mounted.current) return;
          setSessionTurns((prev) =>
            prev.map((t) =>
              t.recordingId === recordingId
                ? { ...t, extractStatus: "ready", extractError: undefined }
                : t,
            ),
          );
          refreshRecordings();
        } catch (e) {
          if (!mounted.current) return;
          setSessionTurns((prev) =>
            prev.map((t) =>
              t.recordingId === recordingId
                ? { ...t, extractStatus: "failed", extractError: message(e) }
                : t,
            ),
          );
        }
      })();
    },
    [mergeMemoriesForRecording, refreshRecordings],
  );

  async function requestFollowUp(payload: PendingFollowUp) {
    setFollowUpError("");
    setPendingFollowUp(payload);
    try {
      const next = await api<{ question: string }>(
        `/interviews/${payload.interviewId}/next-question`,
        "POST",
        {
          latest_response: payload.text.slice(0, 5000),
          language: profile.preferred_language,
          recording_id: payload.recordingId,
        },
      );
      if (!mounted.current) return;
      setPendingFollowUp(null);
      if (readAloud && next.question) {
        pendingAutoSpeak.current = next.question;
      }
      setFollowUp(next.question);
      await loadInterview(payload.interviewId);
    } catch (e) {
      if (mounted.current) {
        setFollowUpError(`Could not generate the next follow-up question: ${message(e)}`);
      }
    }
  }

  async function retryFollowUp() {
    if (!pendingFollowUp) return;
    setFollowUpRetrying(true);
    try {
      await requestFollowUp(pendingFollowUp);
    } finally {
      if (mounted.current) setFollowUpRetrying(false);
    }
  }

  async function startLiveInterview() {
    if (!selectedCategory) return;
    setError("");
    setFollowUpError("");
    setPendingFollowUp(null);
    setFollowUp("");
    setSessionTurns([]);
    setSessionMemories([]);
    setStatus("Starting AI interview…");
    try {
      const started = await api<{ interview_id: string }>("/interviews", "POST", {
        profile_id: id,
        category: selectedCategory.id,
        language: profile.preferred_language,
      });
      await loadInterview(started.interview_id);
      if (!mounted.current) return;
      setMode("live");
    } catch (e) {
      if (mounted.current) setError(message(e));
    } finally {
      if (mounted.current) setStatus("");
    }
  }

  const handleLiveTurnSaved = useCallback(
    (turn: LiveTurnResult) => {
      setSessionTurns((prev) => [
        ...prev,
        {
          recordingId: turn.recordingId,
          question: turn.question,
          isFollowUp: turn.isFollowUp,
          transcriptId: turn.transcriptId,
          text: turn.text,
          original: turn.text,
          extractStatus: "queued",
        },
      ]);
      startBackgroundExtraction(turn.recordingId, turn.transcriptId);
      refreshRecordings();
    },
    [refreshRecordings, startBackgroundExtraction],
  );

  async function startGuidedInterview() {
    if (!selectedCategory) return;
    setError("");
    setFollowUpError("");
    setPendingFollowUp(null);
    setFollowUp("");
    setSessionTurns([]);
    setSessionMemories([]);
    setStatus("Starting guided interview…");
    try {
      const started = await api<{ interview_id: string }>("/interviews", "POST", {
        profile_id: id,
        category: selectedCategory.id,
        language: profile.preferred_language,
      });
      await loadInterview(started.interview_id);
      if (!mounted.current) return;
      setMode("interview");
      if (readAloud && starterQuestion) {
        speakQuestion(starterQuestion, true);
      }
    } catch (e) {
      if (mounted.current) setError(message(e));
    } finally {
      if (mounted.current) setStatus("");
    }
  }

  async function saveAndContinue() {
    if (!clip || !selectedCategory) return;
    setError("");
    setFollowUpError("");
    setPendingFollowUp(null);
    const askedQuestion = question;
    const wasFollowUp = Boolean(followUp);
    const category = selectedCategory.id;

    try {
      let activeInterviewId =
        interview && interview.status === "active" && interview.category === category
          ? interview.interview_id
          : "";
      if (!activeInterviewId) {
        setStatus("Starting interview…");
        const started = await api<{ interview_id: string }>("/interviews", "POST", {
          profile_id: id,
          category,
          language: profile.preferred_language,
        });
        activeInterviewId = started.interview_id;
        await loadInterview(activeInterviewId);
        if (mounted.current) setMode("interview");
      }

      setStatus("Uploading your answer…");
      const recordingDetails: Record<string, unknown> = {
        profile_id: id,
        title: askedQuestion.slice(0, 200),
        recording_type: "interview",
        interview_id: activeInterviewId,
        category,
        language_hint: profile.preferred_language,
      };
      if (clip.seconds != null) {
        recordingDetails.duration_seconds = Math.round(clip.seconds);
      }
      const recordingId = await uploadRecording(clip.wav, recordingDetails, clip.mimeType);

      // Copy voice silently in background for WAV clips.
      if (clip.mimeType === "audio/wav") {
        copyFromStudio(profile, clip.wav).catch(() => {});
      }

      // Reset recorder right away after upload succeeds so the next turn is ready quickly.
      setClip(null);
      setRound((r) => r + 1);

      setStatus("Transcribing your answer…");
      const transcribeJob = await api<{ job_id: string }>(
        `/recordings/${recordingId}/transcribe`,
        "POST",
        { mode: "transcribe", language_code: "unknown" },
      );
      await waitForJob(transcribeJob.job_id);
      const t = await api<{ transcript_id: string; verbatim_transcript: string }>(
        `/recordings/${recordingId}/transcript`,
      );
      if (!mounted.current) return;

      const text = t.verbatim_transcript ?? "";
      setSessionTurns((prev) => [
        ...prev,
        {
          recordingId,
          question: askedQuestion,
          isFollowUp: wasFollowUp,
          transcriptId: t.transcript_id,
          text,
          original: text,
          extractStatus: "queued",
        },
      ]);

      // Kick off memory extraction in the background — DO NOT block the interview!
      startBackgroundExtraction(recordingId, t.transcript_id);

      // Immediately generate the follow-up question (and auto-read aloud via readAloud).
      setStatus("Thinking of the next question…");
      await requestFollowUp({
        interviewId: activeInterviewId,
        text,
        recordingId,
      });
      refreshRecordings();
    } catch (e) {
      if (mounted.current) setError(message(e));
    } finally {
      if (mounted.current) setStatus("");
    }
  }

  async function finishInterview() {
    setFinishing(true);
    setError("");
    try {
      if (interview && interview.status === "active") {
        await api<InterviewDetail>(`/interviews/${interview.interview_id}/complete`, "POST");
        await loadInterview(interview.interview_id);
      }
      if (!mounted.current) return;
      setFollowUp("");
      setFollowUpError("");
      setPendingFollowUp(null);
      setMode("review");
      // Ensure any completed recordings have their latest memories pulled in.
      for (const turn of sessionTurns) {
        if (turn.extractStatus === "ready") {
          mergeMemoriesForRecording(turn.recordingId).catch(() => {});
        }
      }
    } catch (e) {
      if (mounted.current) setError(`Could not finish interview: ${message(e)}`);
    } finally {
      if (mounted.current) setFinishing(false);
    }
  }

  function startAnotherInterview() {
    setInterview(null);
    setSessionTurns([]);
    setSessionMemories([]);
    setFollowUp("");
    setFollowUpError("");
    setPendingFollowUp(null);
    setError("");
    setClip(null);
    setRound((r) => r + 1);
    setMode("idle");
  }

  function selectCategory(categoryId: string) {
    if (categoryId === selectedCategory?.id) return;
    setSelectedCategoryId(categoryId);
    setFollowUp("");
    setFollowUpError("");
    setPendingFollowUp(null);
    if (mode === "idle") {
      setInterview(null);
    }
  }

  async function saveTurnTranscript(recordingId: string, reExtract: boolean) {
    const turn = sessionTurns.find((t) => t.recordingId === recordingId);
    if (!turn || !turn.text.trim()) return;
    setSessionTurns((prev) =>
      prev.map((t) =>
        t.recordingId === recordingId
          ? { ...t, savingTranscript: true, transcriptError: undefined, transcriptSaved: false }
          : t,
      ),
    );
    try {
      if (turn.text.trim() !== turn.original.trim()) {
        await api(`/recordings/${recordingId}/transcript`, "POST", { text: turn.text });
      }
      const latest = await api<{ transcript_id: string; verbatim_transcript: string }>(
        `/recordings/${recordingId}/transcript`,
      );
      if (!mounted.current) return;
      setSessionTurns((prev) =>
        prev.map((t) =>
          t.recordingId === recordingId
            ? {
                ...t,
                transcriptId: latest.transcript_id,
                original: latest.verbatim_transcript,
                text: latest.verbatim_transcript,
                savingTranscript: false,
                transcriptSaved: true,
              }
            : t,
        ),
      );
      if (reExtract) {
        startBackgroundExtraction(recordingId, latest.transcript_id);
      }
    } catch (e) {
      if (mounted.current) {
        setSessionTurns((prev) =>
          prev.map((t) =>
            t.recordingId === recordingId
              ? { ...t, savingTranscript: false, transcriptError: message(e) }
              : t,
          ),
        );
      }
    }
  }

  async function loadTurnAudio(recordingId: string) {
    setSessionTurns((prev) =>
      prev.map((t) => (t.recordingId === recordingId ? { ...t, audioBusy: true } : t)),
    );
    try {
      const res = await api<{ audio_url: string }>(`/recordings/${recordingId}/audio-url`);
      if (!mounted.current) return;
      setSessionTurns((prev) =>
        prev.map((t) =>
          t.recordingId === recordingId ? { ...t, audioUrl: res.audio_url, audioBusy: false } : t,
        ),
      );
    } catch (e) {
      if (mounted.current) {
        setSessionTurns((prev) =>
          prev.map((t) =>
            t.recordingId === recordingId
              ? { ...t, audioBusy: false, transcriptError: `Could not load audio: ${message(e)}` }
              : t,
          ),
        );
      }
    }
  }

  async function resumeRecording(rec: Recording) {
    setError("");
    setStatus(rec.status === "transcribed" ? "Loading transcript…" : "Transcribing recording…");
    try {
      if (rec.status !== "transcribed") {
        const job = await api<{ job_id: string }>(`/recordings/${rec.recording_id}/transcribe`, "POST", {
          mode: "transcribe",
          language_code: "unknown",
        });
        await waitForJob(job.job_id);
      }
      const t = await api<{ transcript_id: string; verbatim_transcript: string }>(
        `/recordings/${rec.recording_id}/transcript`,
      );
      if (!mounted.current) return;
      const alreadyExists = sessionTurns.some((x) => x.recordingId === rec.recording_id);
      if (!alreadyExists) {
        setSessionTurns((prev) => [
          ...prev,
          {
            recordingId: rec.recording_id,
            question: rec.title ?? "Recorded story",
            isFollowUp: false,
            transcriptId: t.transcript_id,
            text: t.verbatim_transcript,
            original: t.verbatim_transcript,
            extractStatus: "queued",
          },
        ]);
      }
      setMode("review");
      startBackgroundExtraction(rec.recording_id, t.transcript_id);
      refreshRecordings();
    } catch (e) {
      if (mounted.current) setError(message(e));
    } finally {
      if (mounted.current) setStatus("");
    }
  }

  async function reviewMemory(memoryId: string, verification_status: "verified" | "rejected") {
    setError("");
    try {
      await api(`/memories/${memoryId}/verify`, "POST", { reviewed: true, verification_status });
      if (!mounted.current) return;
      setSessionMemories((prev) =>
        prev.map((m) => (m.memory_id === memoryId ? { ...m, verification_status } : m)),
      );
    } catch (e) {
      if (mounted.current) setError(message(e));
    }
  }

  async function approveAllMemories() {
    const pending = sessionMemories.filter((m) => m.verification_status === "needs_review");
    for (const m of pending) {
      await reviewMemory(m.memory_id, "verified");
    }
  }

  const threadMessages = interview?.messages ?? [];

  return (
    <div className="relative mx-auto max-w-2xl space-y-8">
      {/* The room warms and breathes while someone is speaking. */}
      <motion.div
        aria-hidden
        className="pointer-events-none fixed inset-0 -z-10 bg-[radial-gradient(50%_40%_at_50%_45%,rgb(248_166_142/0.22),transparent)]"
        animate={live ? { opacity: [0.4, 1, 0.4] } : { opacity: 0 }}
        transition={live ? { duration: 3.2, repeat: Infinity } : { duration: 0.6 }}
      />

      <PageHead
        eyebrow="Memory studio"
        title={mode === "review" ? "Review your interview." : "Let's begin with a story."}
        sub={
          mode === "review"
            ? "Check each transcript, listen back, and approve the memories you want kept."
            : "Listen to each question, speak naturally, and review all transcripts together at the end."
        }
      />

      <ol className="flex flex-wrap justify-center gap-2" aria-label="Progress">
        {STEPS.map((label, i) => (
          <li
            key={label}
            aria-current={i === step ? "step" : undefined}
            className={`flex items-center gap-1.5 rounded-full px-3 py-1 text-xs ${
              i === step ? "bg-gold/20 text-gold" : i < step ? "text-gold/70" : "text-sepia/60"
            }`}
          >
            {i < step && <Check size={12} />} {label}
          </li>
        ))}
      </ol>

      {mode === "live" && interview && selectedCategory && (
        <LiveInterview
          profile={profile}
          category={selectedCategory}
          initialQuestion={starterQuestion}
          interviewId={interview.interview_id}
          turnsCount={sessionTurns.length}
          extractingCount={extractingCount}
          memoriesCount={sessionMemories.length}
          audioCache={audioCache}
          onTurnSaved={handleLiveTurnSaved}
          onQuestionChanged={(q) => {
            setFollowUp(q);
            loadInterview(interview.interview_id);
          }}
          onFinish={finishInterview}
        />
      )}

      {mode !== "review" && mode !== "live" && (
        <>
          <div className="flex justify-center">
            <Portrait
              id={id}
              name={profile.display_name}
              className={`size-36 rounded-full ring-2 transition-shadow duration-700 ${
                live ? "shadow-[0_0_60px_rgb(248_166_142/0.55)] ring-amber" : "ring-gold/30"
              }`}
            />
          </div>

          <div className="space-y-4 text-center">
            <p className="eyebrow">
              {followUp
                ? "Follow-up question"
                : selectedCategory
                  ? `${selectedCategory.name} · Ask them`
                  : "Ask them"}
            </p>

            {categoriesError ? (
              <ErrorNote text={`Could not load interview categories: ${categoriesError}`} />
            ) : !selectedCategory ? (
              <Skeleton rows={1} label="Loading interview topics…" />
            ) : (
              <>
                <AnimatePresence mode="wait">
                  <motion.p
                    key={question}
                    className="font-serif text-3xl leading-snug"
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                  >
                    {question}
                  </motion.p>
                </AnimatePresence>

                {!followUp && selectedCategory.description && (
                  <p className="mx-auto max-w-md text-xs text-sepia">{selectedCategory.description}</p>
                )}

                <div className="flex flex-wrap items-center justify-center gap-2">
                  {mode === "idle" && (
                    <>
                      <button
                        type="button"
                        className="btn"
                        disabled={!!status || live}
                        onClick={startLiveInterview}
                      >
                        <Mic size={15} />
                        Start AI interview (hands-free)
                      </button>
                      <button
                        type="button"
                        className="btn-ghost"
                        disabled={!!status || live}
                        onClick={startGuidedInterview}
                      >
                        <Upload size={14} />
                        Manual / upload mode
                      </button>
                    </>
                  )}
                  {mode === "interview" && (
                    <button
                      type="button"
                      className="btn-ghost"
                      disabled={questionAudioBusy || !question}
                      onClick={() => speakQuestion(question, true)}
                    >
                      <Volume2 size={15} />
                      {questionAudioBusy ? "Preparing audio…" : "Replay question"}
                    </button>
                  )}
                  {mode === "interview" && (
                    <button
                      type="button"
                      className={`cursor-pointer inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs transition ${
                        readAloud
                          ? "bg-gold/25 text-gold ring-1 ring-gold/40"
                          : "text-sepia ring-1 ring-line hover:text-ivory"
                      }`}
                      aria-pressed={readAloud}
                      onClick={() => setReadAloud((v) => !v)}
                    >
                      {readAloud ? <Volume2 size={14} /> : <VolumeX size={14} />}
                      Auto-read questions: {readAloud ? "On" : "Off"}
                    </button>
                  )}
                </div>

                {questionAudioBusy && (
                  <div className="flex justify-center">
                    <Busy text="Generating spoken question (Bulbul)…" />
                  </div>
                )}
                <ErrorNote text={questionAudioError} />
                {questionAudioUrl && (
                  <div className="mx-auto max-w-md text-left">
                    <WavePlayer src={questionAudioUrl} autoPlay={questionAutoPlay} ai />
                  </div>
                )}

                {mode === "idle" && (
                  <div
                    className="flex flex-wrap justify-center gap-2 pt-2"
                    role="tablist"
                    aria-label="Interview categories"
                  >
                    {categories.map((cat) => {
                      const active = cat.id === selectedCategory.id;
                      return (
                        <button
                          key={cat.id}
                          type="button"
                          role="tab"
                          aria-selected={active}
                          disabled={!!status || live}
                          onClick={() => selectCategory(cat.id)}
                          title={cat.description}
                          className={`cursor-pointer rounded-full px-3 py-1.5 text-xs transition disabled:opacity-50 ${
                            active
                              ? "bg-gold/25 text-gold"
                              : "text-sepia ring-1 ring-line hover:text-ivory"
                          }`}
                        >
                          {cat.name}
                        </button>
                      );
                    })}
                  </div>
                )}
              </>
            )}
          </div>

          {followUpError && (
            <div
              role="alert"
              className="space-y-3 rounded-2xl bg-red-50 px-4 py-3 text-sm text-red-700 ring-1 ring-red-200"
            >
              <p>{followUpError}</p>
              {pendingFollowUp && (
                <button
                  type="button"
                  className="btn-ghost bg-white text-red-700 ring-red-200"
                  disabled={followUpRetrying || !!status}
                  onClick={retryFollowUp}
                >
                  <RotateCcw size={14} />
                  {followUpRetrying ? "Retrying…" : "Retry follow-up question"}
                </button>
              )}
            </div>
          )}

          <div className="space-y-4">
            <Recorder
              key={round}
              onClip={setClip}
              onState={(s) => setLive(s === "recording")}
              disabled={!!status || !selectedCategory}
            />
            {clip && !status && (
              <div className="space-y-2">
                <button className="btn mx-auto flex" onClick={saveAndContinue}>
                  Save &amp; next question
                </button>
                {!profile.consents?.some(
                  (c) => c.consent_type === "voice_cloning" && !c.granted && c.revoked_at,
                ) && (
                  <p className="mx-auto max-w-md text-center text-xs text-sepia">
                    Saving also gives permission to copy {profile.display_name}&rsquo;s voice from
                    it, so you can talk with them in Keepsakes. Save only if they agree. You can
                    switch this off in Settings.
                  </p>
                )}
              </div>
            )}
          </div>

          {status && (
            <div className="flex justify-center">
              <Busy text={status} />
            </div>
          )}
          <ErrorNote text={error} />

          {/* Live session status bar & Finish button */}
          {(mode === "interview" || sessionTurns.length > 0) && (
            <section className="panel space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-1">
                  <p className="text-sm font-medium">
                    {sessionTurns.length} answer{sessionTurns.length === 1 ? "" : "s"} recorded
                  </p>
                  <p className="flex flex-wrap items-center gap-2 text-xs text-sepia">
                    {extractingCount > 0 && (
                      <span className="inline-flex items-center gap-1 text-gold">
                        <Loader2 size={12} className="animate-spin" />
                        Finding memories in {extractingCount} answer
                        {extractingCount === 1 ? "" : "s"}…
                      </span>
                    )}
                    {sessionMemories.length > 0 && (
                      <span className="chip">
                        {sessionMemories.length} memor{sessionMemories.length === 1 ? "y" : "ies"} ready
                      </span>
                    )}
                    {failedExtractCount > 0 && (
                      <span className="text-red-600">
                        {failedExtractCount} extraction{failedExtractCount === 1 ? "" : "s"} failed
                      </span>
                    )}
                    {sessionTurns.length === 0 && (
                      <span>Speak your first answer whenever you&rsquo;re ready.</span>
                    )}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {threadMessages.length > 0 && (
                    <button
                      type="button"
                      className="btn-ghost"
                      aria-expanded={showThread}
                      onClick={() => setShowThread((v) => !v)}
                    >
                      <MessageSquareText size={14} />
                      Thread ({threadMessages.length})
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn"
                    disabled={finishing || !!status || live}
                    onClick={finishInterview}
                  >
                    <CheckCircle2 size={15} />
                    {finishing ? "Finishing…" : "Finish interview"}
                  </button>
                </div>
              </div>

              <AnimatePresence initial={false}>
                {showThread && threadMessages.length > 0 && (
                  <motion.ol
                    className="space-y-3 overflow-hidden pt-2"
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    exit={{ opacity: 0, height: 0 }}
                  >
                    {threadMessages.map((msg, i) => {
                      const isAnswer = msg.role === "answer";
                      return (
                        <li
                          key={msg.message_id ?? `${msg.sequence_number}-${i}`}
                          className={
                            isAnswer
                              ? "ml-6 rounded-2xl rounded-br-md bg-gold/10 px-4 py-3 text-sm"
                              : "mr-6 rounded-2xl rounded-bl-md bg-night/70 px-4 py-3 text-sm ring-1 ring-line"
                          }
                        >
                          <p className="mb-1 text-[11px] uppercase tracking-[0.18em] text-sepia">
                            {isAnswer
                              ? profile.display_name
                              : msg.is_follow_up
                                ? "Follow-up question"
                                : "Starter question"}
                          </p>
                          <p className={isAnswer ? "leading-relaxed" : "font-serif text-base leading-snug"}>
                            {msg.content}
                          </p>
                        </li>
                      );
                    })}
                  </motion.ol>
                )}
              </AnimatePresence>
            </section>
          )}
        </>
      )}

      {/* End-of-interview full review screen: transcripts + recordings + extracted memories */}
      {mode === "review" && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-gold/10 px-4 py-3 text-sm text-gold ring-1 ring-gold/25">
            <span className="inline-flex items-center gap-2">
              <CheckCircle2 size={16} />
              Interview complete — {sessionTurns.length} recording
              {sessionTurns.length === 1 ? "" : "s"} saved.
            </span>
            {extractingCount > 0 && (
              <span className="inline-flex items-center gap-1.5 text-xs">
                <Loader2 size={13} className="animate-spin" />
                Still extracting memories for {extractingCount} recording
                {extractingCount === 1 ? "" : "s"}…
              </span>
            )}
          </div>

          <ErrorNote text={error} />

          {/* All Q&A transcripts */}
          <section className="space-y-4">
            <h3 className="text-2xl">Transcripts</h3>
            {sessionTurns.length === 0 ? (
              <p className="text-sm text-sepia">No recordings were saved in this interview.</p>
            ) : (
              sessionTurns.map((turn, i) => {
                const changed = turn.text.trim() !== turn.original.trim();
                return (
                  <motion.div
                    key={turn.recordingId}
                    className="panel space-y-3"
                    initial={{ opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: i * 0.05 }}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="eyebrow">
                          Turn {i + 1} · {turn.isFollowUp ? "Follow-up" : "Question"}
                        </p>
                        <p className="mt-1 font-serif text-xl leading-snug">{turn.question}</p>
                      </div>
                      <span className="chip">
                        {turn.extractStatus === "ready"
                          ? "Memories ready"
                          : turn.extractStatus === "failed"
                            ? "Extraction failed"
                            : "Extracting…"}
                      </span>
                    </div>

                    {turn.audioUrl ? (
                      <WavePlayer src={turn.audioUrl} ai={false} />
                    ) : (
                      <button
                        type="button"
                        className="btn-ghost"
                        disabled={turn.audioBusy}
                        onClick={() => loadTurnAudio(turn.recordingId)}
                      >
                        <Play size={14} />
                        {turn.audioBusy ? "Loading audio…" : "Play original recording"}
                      </button>
                    )}

                    <textarea
                      className="field min-h-28 font-serif !text-base leading-relaxed"
                      aria-label={`Transcript for turn ${i + 1}`}
                      value={turn.text}
                      onChange={(e) => {
                        const val = e.target.value;
                        setSessionTurns((prev) =>
                          prev.map((t) =>
                            t.recordingId === turn.recordingId
                              ? { ...t, text: val, transcriptSaved: false }
                              : t,
                          ),
                        );
                      }}
                    />

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        className="btn-ghost"
                        disabled={turn.savingTranscript || !turn.text.trim() || !changed}
                        onClick={() => saveTurnTranscript(turn.recordingId, false)}
                      >
                        {turn.savingTranscript ? "Saving…" : "Save edits"}
                      </button>
                      <button
                        type="button"
                        className="btn-ghost"
                        disabled={
                          turn.savingTranscript ||
                          !turn.text.trim() ||
                          turn.extractStatus === "extracting"
                        }
                        onClick={() => saveTurnTranscript(turn.recordingId, true)}
                      >
                        <RotateCcw size={14} />
                        {turn.extractStatus === "failed"
                          ? "Retry extraction"
                          : changed
                            ? "Save & re-extract memories"
                            : "Re-extract memories"}
                      </button>
                      {turn.transcriptSaved && (
                        <span className="text-xs text-gold">Saved</span>
                      )}
                    </div>

                    {turn.transcriptError && <ErrorNote text={turn.transcriptError} />}
                    {turn.extractError && (
                      <ErrorNote text={`Memory extraction error: ${turn.extractError}`} />
                    )}
                  </motion.div>
                );
              })
            )}
          </section>

          {/* All extracted memories */}
          <section className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-2xl">Extracted memories ({sessionMemories.length})</h3>
              {pendingReviewCount > 0 && (
                <button type="button" className="btn" onClick={approveAllMemories}>
                  <Check size={15} />
                  Approve all ({pendingReviewCount})
                </button>
              )}
            </div>
            {sessionMemories.length === 0 ? (
              <p className="text-sm text-sepia">
                {extractingCount > 0
                  ? "Still extracting memories from your answers…"
                  : "No new memories were extracted from this interview."}
              </p>
            ) : (
              <>
                <p className="text-sm text-sepia">
                  Only approved memories are used in Ask, Companion, and Keepsakes.
                </p>
                {sessionMemories.map((m, i) => (
                  <motion.div
                    key={m.memory_id}
                    className="panel space-y-3"
                    initial={{ opacity: 0, y: 16 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: i * 0.05 }}
                  >
                    <h4 className="font-serif text-xl">{m.title}</h4>
                    <p className="text-sm text-sepia">{m.summary}</p>
                    {m.verification_status === "needs_review" ? (
                      <div className="flex gap-2">
                        <button
                          className="btn"
                          onClick={() => reviewMemory(m.memory_id, "verified")}
                        >
                          Approve
                        </button>
                        <button
                          className="btn-ghost"
                          onClick={() => reviewMemory(m.memory_id, "rejected")}
                        >
                          Reject
                        </button>
                      </div>
                    ) : (
                      <p className="chip">
                        {m.verification_status === "verified" ? "Approved" : "Rejected"}
                      </p>
                    )}
                  </motion.div>
                ))}
              </>
            )}
          </section>

          <div className="flex flex-wrap justify-center gap-3 pt-2">
            <button type="button" className="btn" onClick={onDone}>
              Open the archive
            </button>
            <button type="button" className="btn-ghost" onClick={startAnotherInterview}>
              Start another interview
            </button>
          </div>
        </div>
      )}

      {recordings.some(
        (r) =>
          r.recording_type !== "voice_sample" &&
          ["uploaded", "transcribed", "failed"].includes(r.status),
      ) && (
        <div className="panel">
          <h3 className="text-xl">Unfinished recordings</h3>
          <ul className="divide-y divide-line">
            {recordings
              .filter(
                (r) =>
                  r.recording_type !== "voice_sample" &&
                  ["uploaded", "transcribed", "failed"].includes(r.status),
              )
              .map((r) => (
                <li
                  key={r.recording_id}
                  className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm"
                >
                  <span>
                    {r.title ?? "Story"} <span className="chip">{r.status}</span>
                  </span>
                  <button
                    className="btn-ghost"
                    disabled={!!status}
                    onClick={() => resumeRecording(r)}
                  >
                    Continue
                  </button>
                </li>
              ))}
          </ul>
        </div>
      )}
    </div>
  );
}
