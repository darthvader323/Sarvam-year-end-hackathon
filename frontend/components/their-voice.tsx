"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, message, waitForJob } from "@/lib/api";
import { approveVoice, copying, copyVoice } from "@/lib/voice-copy";
import type { Profile, Recording, Voice } from "@/lib/types";
import { Busy, ErrorNote } from "./ui";
import { WavePlayer } from "./wave-player";

/** Their copied voice. With their permission it is made from their first saved story, without being asked. */
export function TheirVoice({ profile, onChange, onVoices }: { profile: Profile; onChange: () => void; onVoices?: (voices: Voice[]) => void }) {
  const id = profile.profile_id;
  const cloning = !!profile.consents?.find((c) => c.consent_type === "voice_cloning")?.granted;
  const [voices, setVoices] = useState<Voice[] | null>(null);
  const [recordings, setRecordings] = useState<Recording[] | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const tried = useRef(false);
  const changed = useRef(onChange);
  changed.current = onChange;
  const report = useRef(onVoices);
  report.current = onVoices;

  const load = useCallback(() => {
    api<Voice[]>(`/voices?profile_id=${id}`).then((v) => { setVoices(v); report.current?.(v); }).catch((e) => setError(message(e)));
  }, [id]);
  useEffect(load, [load, cloning]);

  useEffect(() => {
    api<Recording[]>(`/recordings?profile_id=${id}`).then(setRecordings).catch((e) => setError(message(e)));
  }, [id]);

  // "First" means the oldest saved story long enough to copy.
  const first = recordings
    ?.filter((r) => r.recording_type !== "voice_sample" && !["created", "uploading"].includes(r.status) && (r.duration_seconds ?? 0) >= 5)
    .sort((a, b) => a.created_at.localeCompare(b.created_at))[0];
  const live = voices?.filter((v) => v.status !== "revoked") ?? [];

  async function act(label: string, work: () => Promise<unknown>) {
    setBusy(label);
    setError("");
    try {
      await work();
    } catch (e) {
      setError(message(e));
    }
    setBusy("");
    load();
    onChange();
  }

  const testVoice = (voiceId: string) =>
    act("Generating a test sentence…", async () => {
      const hindi = profile.preferred_language.startsWith("hi");
      const job = await api(`/voices/${voiceId}/test`, "POST", {
        text: hindi ? "नमस्ते। यह मेरी आवाज़ का एक परीक्षण है।" : "Hello. This is a test of my preserved voice.",
        language: hindi ? "hi-IN" : "en-IN",
      });
      await waitForJob(job.job_id);
    });

  const WAIT = "Getting their voice ready…";
  const copy = (source: () => Promise<Blob>) => act(WAIT, () => copyVoice(profile, source));
  const copyFirst = () =>
    copy(async () => (await fetch((await api(`/recordings/${first!.recording_id}/audio-url`)).audio_url)).blob());

  // A copy started in the Studio may still be going: wait for it, then show the result.
  useEffect(() => {
    const job = copying(id);
    if (!job) return;
    // That job is this screen's attempt: what was loaded before it finished is out of date.
    tried.current = true;
    setBusy(WAIT);
    job.catch((e) => setError(message(e))).finally(() => { setBusy(""); load(); changed.current(); });
  }, [id, load]);

  useEffect(() => {
    if (profile.role !== "owner" || tried.current || copying(id) || !cloning || voices === null || recordings === null) return;
    if (live.some((v) => v.status === "approved")) return;
    const ready = live.find((v) => v.status === "ready");
    if (ready) {
      tried.current = true;
      act(WAIT, () => approveVoice(profile, ready));
    } else if (first && !live.length && !recordings.some((r) => r.recording_type === "voice_sample")) {
      // Only once ever: a saved sample means it was tried, so deleting a voice is not undone.
      tried.current = true;
      copyFirst();
    }
  });

  return (
    <section className="panel space-y-4">
      <h3 className="text-2xl">Their voice</h3>
      <ErrorNote text={error} />
      {busy && <Busy text={busy} />}
      {!cloning && busy !== WAIT ? (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="accent-amber" checked={false} disabled={!!busy} onChange={() => act("Saving…", () => api(`/profiles/${id}/consent`, "POST", { consent_type: "voice_cloning", granted: true }))} />
          {profile.display_name} has agreed to a copy of their voice being made and used.
        </label>
      ) : (
        <>
          <p className="text-sm text-sepia">Copied automatically from the first story saved for {profile.display_name}.</p>
          {recordings && !first && <p className="text-sm">No saved story is long enough yet. Record one of theirs in the Studio, then come back.</p>}
          {first && voices && !live.length && !busy && <button className="btn" onClick={copyFirst}>Copy their voice again</button>}
          <label className="block cursor-pointer text-sm text-sepia underline underline-offset-4">
            Or use an audio file of them
            <input type="file" accept="audio/*" className="sr-only" disabled={!!busy} onChange={(e) => { const file = e.target.files?.[0]; if (file) copy(async () => file); e.target.value = ""; }} />
          </label>
          {live.map((v) => (
            <div key={v.voice_profile_id} className="space-y-2 border-t border-line pt-3">
              <p className="text-sm">{v.display_name} <span className="chip">{v.status}</span></p>
              {v.error_message && <p className="text-sm text-ivory">{v.error_message}</p>}
              {v.test_audio_url && <WavePlayer src={v.test_audio_url} ai />}
              <div className="flex flex-wrap gap-2">
                {(v.status === "ready" || v.status === "approved") && (
                  <button className="btn-ghost" disabled={!!busy} onClick={() => testVoice(v.voice_profile_id)}>Test</button>
                )}
                <button className="btn-ghost" disabled={!!busy} onClick={() => act("Deleting…", () => api(`/voices/${v.voice_profile_id}`, "DELETE"))}>Delete voice</button>
              </div>
            </div>
          ))}
        </>
      )}
    </section>
  );
}
