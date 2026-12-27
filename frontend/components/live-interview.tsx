"use client";

import { CheckCircle2, Loader2, Mic, Pause, RotateCcw, SkipForward } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import type { AgentFaceState } from "@/lib/agent-stage";
import { api, message, narrate, toWav, uploadRecording, waitForJob } from "@/lib/api";
import type { InterviewCategory, Profile } from "@/lib/types";
import { VoiceSession } from "@/lib/voice";
import { copyFromStudio } from "@/lib/voice-copy";
import { TwoEyes } from "./two-eyes";
import { ErrorNote } from "./ui";

const STORY_QUIET_MS = 2800;
const STORY_IDLE_MS = 45000;
const STORY_MAX_MS = 120000;

type Phase =
  | "starting"
  | "voicing"
  | "speaking"
  | "listening"
  | "uploading"
  | "transcribing"
  | "thinking"
  | "paused";

const CAPTION: Record<Phase, string> = {
  starting: "Opening microphone…",
  voicing: "Preparing the question…",
  speaking: "Speaking — tap the face to skip",
  listening: "Listening — speak naturally, pause when done",
  uploading: "Saving your answer…",
  transcribing: "Transcribing what you shared…",
  thinking: "Thinking of the next question…",
  paused: "Interview paused",
};

const FACE: Record<Phase, AgentFaceState> = {
  starting: "thinking",
  voicing: "thinking",
  speaking: "speaking",
  listening: "listening",
  uploading: "thinking",
  transcribing: "searching",
  thinking: "thinking",
  paused: "idle",
};

const clock = (ms: number) => {
  const total = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
};

export type LiveTurnResult = {
  recordingId: string;
  question: string;
  isFollowUp: boolean;
  transcriptId: string;
  text: string;
};

/** Hands-free Mercor / micro1-style guided oral-history interview. */
export function LiveInterview({
  profile,
  category,
  initialQuestion,
  interviewId,
  turnsCount,
  extractingCount,
  memoriesCount,
  audioCache,
  onTurnSaved,
  onQuestionChanged,
  onFinish,
}: {
  profile: Profile;
  category: InterviewCategory;
  initialQuestion: string;
  interviewId: string;
  turnsCount: number;
  extractingCount: number;
  memoriesCount: number;
  audioCache: React.MutableRefObject<Map<string, string>>;
  onTurnSaved: (turn: LiveTurnResult) => void;
  onQuestionChanged: (question: string) => void;
  onFinish: () => void;
}) {
  const [phase, setPhase] = useState<Phase>("starting");
  const [currentQuestion, setCurrentQuestion] = useState(initialQuestion);
  const [isFollowUp, setIsFollowUp] = useState(false);
  const [lastHeard, setLastHeard] = useState("");
  const [elapsedMs, setElapsedMs] = useState(0);
  const [silenceMs, setSilenceMs] = useState(0);
  const [spoke, setSpoke] = useState(false);
  const [error, setError] = useState("");
  const [retryState, setRetryState] = useState<{
    kind: "followup";
    text: string;
    recordingId: string;
  } | null>(null);
  const [finishing, setFinishing] = useState(false);
  const [voiceLevel, setVoiceLevel] = useState<{ current: number } | undefined>(undefined);

  const sessionRef = useRef<VoiceSession | null>(null);
  const aliveRef = useRef(true);
  const onTurnSavedRef = useRef(onTurnSaved);
  const onQuestionChangedRef = useRef(onQuestionChanged);
  onTurnSavedRef.current = onTurnSaved;
  onQuestionChangedRef.current = onQuestionChanged;

  const stopSession = useCallback(() => {
    sessionRef.current?.close();
    sessionRef.current = null;
  }, []);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
      stopSession();
    };
  }, [stopSession]);

  const fetchQuestionAudio = useCallback(
    async (text: string): Promise<string | null> => {
      const key = `${text}:${profile.preferred_language}`;
      const cached = audioCache.current.get(key);
      if (cached) return cached;
      try {
        const url = await narrate({
          profile_id: profile.profile_id,
          memory_id: null,
          text,
          language: profile.preferred_language,
          speaker_type: "preset",
          style: "warm",
        });
        audioCache.current.set(key, url);
        return url;
      } catch (e) {
        if (aliveRef.current) {
          setError(`Could not read question aloud (you can still read and answer it): ${message(e)}`);
        }
        return null;
      }
    },
    [audioCache, profile.preferred_language, profile.profile_id],
  );

  const runLoop = useCallback(
    async (startQuestion: string, startIsFollowUp: boolean, skipSpeakFirst = false) => {
      stopSession();
      setError("");
      setRetryState(null);
      setPhase("starting");

      const voice = new VoiceSession();
      voice.wake();
      sessionRef.current = voice;
      setVoiceLevel(voice.level);
      const isCurrent = () => aliveRef.current && sessionRef.current === voice;

      let questionText = startQuestion;
      let questionFollowUp = startIsFollowUp;
      let skipSpeak = skipSpeakFirst;
      let silentRounds = 0;

      try {
        await voice.open();

        while (isCurrent()) {
          setCurrentQuestion(questionText);
          setIsFollowUp(questionFollowUp);

          // 1. Speak the question aloud via Bulbul v4 Pro
          if (!skipSpeak) {
            setPhase("voicing");
            const audioUrl = await fetchQuestionAudio(questionText);
            if (!isCurrent()) return;
            if (audioUrl) {
              setPhase("speaking");
              await voice.play(audioUrl);
              if (!isCurrent()) return;
            }
          }
          skipSpeak = false;

          // 2. Automatically open mic & listen with storytelling-friendly silence detection
          setElapsedMs(0);
          setSilenceMs(0);
          setSpoke(false);
          setPhase("listening");

          const rawBlob = await voice.listen({
            quietAfterSpeechMs: STORY_QUIET_MS,
            giveUpWithoutSpeechMs: STORY_IDLE_MS,
            longestTurnMs: STORY_MAX_MS,
            onProgress: (info) => {
              if (!isCurrent()) return;
              setElapsedMs(info.elapsedMs);
              setSilenceMs(info.silenceMs);
              setSpoke(info.spoke);
            },
          });
          if (!isCurrent()) return;

          if (!rawBlob) {
            if (++silentRounds >= 2) {
              stopSession();
              setPhase("paused");
              return;
            }
            continue;
          }
          silentRounds = 0;

          // 3. Convert to WAV & upload
          setPhase("uploading");
          const { wav, seconds } = await toWav(rawBlob);
          if (!isCurrent()) return;

          const recordingId = await uploadRecording(
            wav,
            {
              profile_id: profile.profile_id,
              title: questionText.slice(0, 200),
              recording_type: "interview",
              interview_id: interviewId,
              category: category.id,
              language_hint: profile.preferred_language,
              duration_seconds: Math.round(seconds),
            },
            "audio/wav",
          );
          if (!isCurrent()) return;

          // Attempt voice cloning silently in the background.
          copyFromStudio(profile, wav).catch(() => {});

          // 4. Transcribe via Saaras v4
          setPhase("transcribing");
          const txJob = await api<{ job_id: string }>(`/recordings/${recordingId}/transcribe`, "POST", {
            mode: "transcribe",
            language_code: "unknown",
          });
          await waitForJob(txJob.job_id);
          const transcript = await api<{ transcript_id: string; verbatim_transcript: string }>(
            `/recordings/${recordingId}/transcript`,
          );
          if (!isCurrent()) return;

          const answerText = (transcript.verbatim_transcript ?? "").trim();
          setLastHeard(answerText);

          // Hand turn off to parent so memory extraction runs silently in background!
          onTurnSavedRef.current({
            recordingId,
            question: questionText,
            isFollowUp: questionFollowUp,
            transcriptId: transcript.transcript_id,
            text: answerText,
          });

          // 5. Immediately generate personalized follow-up question
          setPhase("thinking");
          try {
            const next = await api<{ question: string }>(
              `/interviews/${interviewId}/next-question`,
              "POST",
              {
                latest_response: answerText.slice(0, 5000),
                language: profile.preferred_language,
                recording_id: recordingId,
              },
            );
            if (!isCurrent()) return;
            questionText = next.question;
            questionFollowUp = true;
            onQuestionChangedRef.current(next.question);
          } catch (e) {
            if (!isCurrent()) return;
            stopSession();
            setPhase("paused");
            setRetryState({ kind: "followup", text: answerText, recordingId });
            setError(`Could not generate the next follow-up question: ${message(e)}`);
            return;
          }
        }
      } catch (e) {
        if (!isCurrent()) return;
        stopSession();
        setPhase("paused");
        setError(
          e instanceof DOMException && e.name === "NotAllowedError"
            ? "Please allow microphone access to start the AI interview."
            : message(e),
        );
      }
    },
    [category.id, fetchQuestionAudio, interviewId, profile, stopSession],
  );

  // Auto-start cleanly once mounted. Deferring by a tick avoids React Strict Mode's
  // mount -> unmount -> remount double-calling getUserMedia() and aborting the session.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      if (aliveRef.current) {
        runLoop(initialQuestion, false, false);
      }
    }, 0);
    return () => {
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function retryFollowUp() {
    if (!retryState) return;
    setError("");
    setPhase("thinking");
    try {
      const next = await api<{ question: string }>(
        `/interviews/${interviewId}/next-question`,
        "POST",
        {
          latest_response: retryState.text.slice(0, 5000),
          language: profile.preferred_language,
          recording_id: retryState.recordingId,
        },
      );
      if (!aliveRef.current) return;
      setRetryState(null);
      onQuestionChangedRef.current(next.question);
      runLoop(next.question, true, false);
    } catch (e) {
      if (!aliveRef.current) return;
      setPhase("paused");
      setError(`Could not generate the next follow-up question: ${message(e)}`);
    }
  }

  function handlePause() {
    stopSession();
    setPhase("paused");
  }

  function handleFinish() {
    setFinishing(true);
    stopSession();
    onFinish();
  }

  const busy = phase === "starting" || phase === "voicing" || phase === "uploading" || phase === "transcribing" || phase === "thinking";
  const silenceRatio = spoke ? Math.min(1, silenceMs / STORY_QUIET_MS) : 0;

  return (
    <div className="panel space-y-6 py-8 text-center">
      <div className="flex flex-wrap items-center justify-center gap-2 text-xs text-sepia">
        <span className="chip">{category.name}</span>
        <span className="chip">
          {turnsCount} answer{turnsCount === 1 ? "" : "s"} saved
        </span>
        {extractingCount > 0 && (
          <span className="inline-flex items-center gap-1 rounded-full bg-gold/15 px-3 py-1 text-gold">
            <Loader2 size={12} className="animate-spin" />
            Finding memories ({extractingCount})
          </span>
        )}
        {memoriesCount > 0 && (
          <span className="chip">
            {memoriesCount} memor{memoriesCount === 1 ? "y" : "ies"} ready
          </span>
        )}
      </div>

      {/* Animated AI interviewer face */}
      <div className="flex flex-col items-center gap-3">
        <button
          type="button"
          className="cursor-pointer rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-gold"
          aria-label={
            phase === "speaking"
              ? "Skip question audio"
              : phase === "listening"
                ? "Done speaking"
                : phase === "paused"
                  ? "Resume interview"
                  : CAPTION[phase]
          }
          onClick={() => {
            if (phase === "speaking" || phase === "listening") {
              sessionRef.current?.skip();
            } else if (phase === "paused" && !retryState) {
              runLoop(currentQuestion, isFollowUp, false);
            }
          }}
        >
          <TwoEyes
            state={FACE[phase]}
            level={voiceLevel}
            size={210}
            interactive={false}
          />
        </button>

        <p role="status" className="text-xs uppercase tracking-[0.22em] text-gold">
          {CAPTION[phase]}
        </p>

        {phase === "listening" && (
          <div className="mx-auto w-full max-w-xs space-y-1.5">
            <p className="font-mono text-sm tabular-nums text-sepia">
              {clock(elapsedMs)}
              {spoke && silenceMs > 400
                ? ` · wrapping up in ${Math.max(1, Math.ceil((STORY_QUIET_MS - silenceMs) / 1000))}s`
                : spoke
                  ? " · hearing you…"
                  : " · waiting for you to start"}
            </p>
            <div className="h-1.5 overflow-hidden rounded-full bg-line">
              <div
                className="h-full rounded-full bg-amber transition-all duration-100"
                style={{ width: `${Math.round(silenceRatio * 100)}%` }}
              />
            </div>
          </div>
        )}
      </div>

      {/* Active question text (read along anytime) */}
      <div className="mx-auto max-w-xl space-y-2">
        <p className="eyebrow">{isFollowUp ? "Follow-up question" : "Starter question"}</p>
        <AnimatePresence mode="wait">
          <motion.p
            key={currentQuestion}
            className="font-serif text-2xl leading-snug sm:text-3xl"
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
          >
            {currentQuestion}
          </motion.p>
        </AnimatePresence>
      </div>

      {lastHeard && phase !== "listening" && (
        <p className="mx-auto max-w-lg truncate rounded-full bg-night/60 px-4 py-1.5 text-xs text-sepia">
          Heard: &ldquo;{lastHeard}&rdquo;
        </p>
      )}

      <ErrorNote text={error} />

      {/* Always-clear controls */}
      <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
        {phase === "listening" && (
          <button type="button" className="btn" onClick={() => sessionRef.current?.skip()}>
            <SkipForward size={15} />
            I&rsquo;m done speaking
          </button>
        )}

        {phase === "speaking" && (
          <button type="button" className="btn-ghost" onClick={() => sessionRef.current?.skip()}>
            <SkipForward size={15} />
            Skip &amp; answer now
          </button>
        )}

        {phase === "paused" && retryState && (
          <button type="button" className="btn" onClick={retryFollowUp}>
            <RotateCcw size={15} />
            Retry follow-up question
          </button>
        )}

        {phase === "paused" && !retryState && (
          <>
            <button
              type="button"
              className="btn"
              onClick={() => runLoop(currentQuestion, isFollowUp, false)}
            >
              <Mic size={15} />
              Resume &amp; replay question
            </button>
            <button
              type="button"
              className="btn-ghost"
              onClick={() => runLoop(currentQuestion, isFollowUp, true)}
            >
              Answer without replay
            </button>
          </>
        )}

        {(phase === "listening" || phase === "speaking") && (
          <button type="button" className="btn-ghost" onClick={handlePause}>
            <Pause size={15} />
            Pause
          </button>
        )}

        <button
          type="button"
          className={phase === "listening" ? "btn-ghost" : "btn"}
          disabled={finishing || phase === "uploading" || phase === "transcribing"}
          onClick={handleFinish}
        >
          <CheckCircle2 size={15} />
          {finishing ? "Finishing…" : "Finish interview"}
        </button>
      </div>

      {busy && (
        <p className="flex items-center justify-center gap-2 text-xs text-sepia">
          <Loader2 size={13} className="animate-spin text-gold" />
          Memories are extracted automatically in the background — review everything when you finish.
        </p>
      )}
    </div>
  );
}
