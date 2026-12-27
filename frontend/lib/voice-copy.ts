import { api, toWav, uploadRecording, waitForJob } from "./api";
import type { Profile, Recording, Voice } from "./types";

// One copy at a time per person. It lives outside any screen, so it carries on when you move between tabs.
const running = new Map<string, Promise<void>>();
export const copying = (profileId: string) => running.get(profileId);

function track(profileId: string, work: () => Promise<void>) {
  let job = running.get(profileId);
  if (!job) {
    job = work().finally(() => running.delete(profileId));
    running.set(profileId, job);
  }
  return job;
}

/** Make a test sentence if there is none, then approve the voice for use. */
async function finish(profile: Profile, voice: Pick<Voice, "voice_profile_id" | "test_audio_url">) {
  if (!voice.test_audio_url) {
    const hindi = profile.preferred_language.startsWith("hi");
    const job = await api(`/voices/${voice.voice_profile_id}/test`, "POST", {
      text: hindi ? "नमस्ते। यह मेरी आवाज़ का एक परीक्षण है।" : "Hello. This is a test of my preserved voice.",
      language: hindi ? "hi-IN" : "en-IN",
    });
    await waitForJob(job.job_id);
  }
  await api(`/voices/${voice.voice_profile_id}/approve`, "POST", { approved: true });
}

/** The first 20 seconds are plenty for a copy, and keep within what the service accepts. */
async function create(profile: Profile, audio: Blob) {
  const { wav, seconds } = await toWav(audio, 20);
  if (seconds < 5) throw new Error("The audio must be at least 5 seconds long.");
  const recordingId = await uploadRecording(wav, {
    profile_id: profile.profile_id,
    title: "Voice sample",
    recording_type: "voice_sample",
    language_hint: profile.preferred_language,
    duration_seconds: Math.round(seconds),
  });
  const created = await api("/voices/create", "POST", {
    profile_id: profile.profile_id,
    recording_id: recordingId,
    display_name: profile.display_name,
    language: profile.preferred_language,
  });
  await waitForJob(created.job_id);
  await finish(profile, { voice_profile_id: created.voice_profile_id });
}

export const copyVoice = (profile: Profile, source: () => Promise<Blob>) =>
  track(profile.profile_id, async () => create(profile, await source()));

export const approveVoice = (profile: Profile, voice: Voice) => track(profile.profile_id, () => finish(profile, voice));

/**
 * Saving a story in the Studio is the permission to copy the voice from it (the Studio says so).
 * A permission that was switched off stays off, and a voice that was already tried is left alone.
 */
export const copyFromStudio = (profile: Profile, story: Blob) =>
  track(profile.profile_id, async () => {
    const id = profile.profile_id;
    const [fresh, voices, recordings] = await Promise.all([
      api<Profile>(`/profiles/${id}`),
      api<Voice[]>(`/voices?profile_id=${id}`),
      api<Recording[]>(`/recordings?profile_id=${id}`),
    ]);
    if (fresh.role !== "owner") return;
    const consent = fresh.consents?.find((c) => c.consent_type === "voice_cloning");
    if (consent?.revoked_at && !consent.granted) return;
    if (voices.some((v) => v.status !== "revoked") || recordings.some((r) => r.recording_type === "voice_sample")) return;
    // Too short to copy: a later, longer story will do it.
    if ((await toWav(story, 20)).seconds < 5) return;
    if (!consent?.granted) {
      await api(`/profiles/${id}/consent`, "POST", { consent_type: "voice_cloning", granted: true, consent_method: "studio_first_recording" });
    }
    await create(profile, story);
  });
