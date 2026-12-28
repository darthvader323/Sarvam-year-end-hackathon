"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, LANGUAGES, message, toPortrait } from "@/lib/api";
import type { Profile } from "@/lib/types";
import { FamilyAccess } from "./family-access";
import { TheirVoice } from "./their-voice";
import { forgetPhoto, Busy, ConfirmDialog, ErrorNote, Portrait } from "./ui";

export function Settings({ profile, onChange }: { profile: Profile; onChange: () => void }) {
  const router = useRouter();
  const id = profile.profile_id;
  const owner = profile.role === "owner";
  const canEdit = owner || profile.role === "editor";
  const granted = (type: string) => !!profile.consents?.find((c) => c.consent_type === type)?.granted;
  const story = granted("story_storage");
  const cloning = granted("voice_cloning");
  // Viewers have nothing to change here but their own access.
  const sections = [
    ...(canEdit ? [["about", "About them"] as const] : []),
    ["family", "Family"] as const,
    ...(owner ? [["privacy", "Voice & privacy"] as const] : []),
  ];
  const [section, setSection] = useState<"about" | "family" | "privacy">(canEdit ? "about" : "family");
  const [name, setName] = useState(profile.display_name);
  const [description, setDescription] = useState(profile.description ?? "");
  const [language, setLanguage] = useState(profile.preferred_language);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState("");
  const [photo, setPhoto] = useState(0);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState("");

  async function act(label: string, work: () => Promise<unknown>) {
    setBusy(label);
    setError("");
    try {
      await work();
    } catch (e) {
      setError(message(e));
    }
    setBusy("");
    onChange();
  }

  const setConsent = (type: string, value: boolean) =>
    act("Saving…", () => api(`/profiles/${id}/consent`, "POST", { consent_type: type, granted: value }));

  const changed = name.trim() !== profile.display_name || description.trim() !== (profile.description ?? "") || language !== profile.preferred_language;
  const saveDetails = (e: React.FormEvent) => {
    e.preventDefault();
    act("Saving…", async () => {
      await api(`/profiles/${id}`, "PATCH", { display_name: name.trim(), description: description.trim() || null, preferred_language: language });
      setSaved(true);
    });
  };

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div role="group" aria-label="Settings section" className="mx-auto flex w-fit max-w-full gap-1 rounded-full bg-white/85 p-1 ring-1 ring-black/10">
        {sections.map(([key, label]) => (
          <button key={key} aria-pressed={section === key} onClick={() => setSection(key)} className={`cursor-pointer rounded-full px-4 py-1.5 text-sm transition-colors sm:px-5 ${section === key ? "bg-gold text-night" : "text-sepia hover:text-ivory"}`}>
            {label}
          </button>
        ))}
      </div>
      <ErrorNote text={error} />
      {busy && <Busy text={busy} />}

      {section === "about" && (
        <section className="panel space-y-4">
          <div className="flex items-center gap-4">
            <Portrait id={id} name={profile.display_name} version={photo} className="size-20 rounded-2xl" />
            <label className="btn-ghost">
              Change photograph
              <input
                type="file"
                accept="image/*"
                className="sr-only"
                disabled={!!busy || !story}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) act("Saving the photograph…", async () => { await api(`/profiles/${id}/photo`, "POST", await toPortrait(file)); forgetPhoto(id); setPhoto((v) => v + 1); });
                  e.target.value = "";
                }}
              />
            </label>
          </div>
          <form onSubmit={saveDetails} onChange={() => setSaved(false)} className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-xs text-sepia">
              Name
              <input className="field text-ivory" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="space-y-1 text-xs text-sepia">
              Language they speak
              <select className="field text-ivory" value={language} onChange={(e) => { setLanguage(e.target.value); setSaved(false); }}>
                {LANGUAGES.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
            </label>
            <label className="space-y-1 text-xs text-sepia sm:col-span-2">
              Relationship or description
              <input className="field text-ivory" maxLength={1000} placeholder="e.g. Grandfather" value={description} onChange={(e) => setDescription(e.target.value)} />
            </label>
            <div className="flex items-center gap-3 sm:col-span-2">
              <button className="btn" disabled={!!busy || !changed || !name.trim()}>Save changes</button>
              {saved && !changed && <span role="status" className="text-sm">Saved</span>}
            </div>
          </form>
        </section>
      )}

      {section === "family" && <FamilyAccess profile={profile} />}

      {section === "privacy" && (
        <>
          <section className="panel space-y-3">
            <h3 className="text-xl">Permissions</h3>
            {([
              ["story_storage", story, "Record and store their stories"],
              ["voice_cloning", cloning, "Create and use a copy of their voice"],
            ] as const).map(([type, on, label]) => (
              <label key={type} className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="accent-amber" checked={on} disabled={!!busy} onChange={(e) => setConsent(type, e.target.checked)} />
                {label}
              </label>
            ))}
            <p className="text-xs text-sepia">Only tick a box if this person has agreed to it. Removing voice permission deletes any cloned voice.</p>
          </section>

          {cloning && <TheirVoice profile={profile} onChange={onChange} />}

          <section className="panel flex flex-wrap items-center justify-between gap-3">
            <div>
              <h3 className="text-xl">Delete everything</h3>
              <p className="text-sm text-sepia">Recordings, memories, voice and audio. This cannot be undone.</p>
            </div>
            <button
              className="btn-ghost"
              disabled={!!busy}
              onClick={() => setConfirmDelete(true)}
            >
              Delete this profile
            </button>
          </section>
          <ConfirmDialog
            open={confirmDelete}
            title="Delete this profile?"
            message="This permanently removes all recordings, transcripts, memories, voice clones, and generated audio. This cannot be undone."
            confirmLabel="Delete everything"
            danger
            busy={deleting}
            requireText={profile.display_name}
            onClose={() => setConfirmDelete(false)}
            onConfirm={() => {
              setDeleting(true);
              setError("");
              api(`/profiles/${id}`, "DELETE")
                .then(() => router.replace("/family"))
                .catch((e) => {
                  setError(message(e));
                  setDeleting(false);
                  setConfirmDelete(false);
                });
            }}
          />
        </>
      )}
    </div>
  );
}
