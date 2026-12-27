"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, message, toPortrait } from "@/lib/api";
import type { Profile } from "@/lib/types";
import { TheirVoice } from "./their-voice";
import { forgetPhoto, Busy, ErrorNote, PageHead, Portrait } from "./ui";

export function Settings({ profile, onChange }: { profile: Profile; onChange: () => void }) {
  const router = useRouter();
  const id = profile.profile_id;
  const granted = (type: string) => !!profile.consents?.find((c) => c.consent_type === type)?.granted;
  const story = granted("story_storage");
  const cloning = granted("voice_cloning");
  const [busy, setBusy] = useState("");
  const [photo, setPhoto] = useState(0);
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

  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <PageHead eyebrow="Settings" title="Their permissions." sub="Nothing is recorded or copied without consent." />
      <ErrorNote text={error} />
      {busy && <Busy text={busy} />}

      <div className="grid gap-4 lg:grid-cols-2 lg:items-start">
      <div className="space-y-4">
      <section className="panel flex items-center gap-5">
        <Portrait id={id} name={profile.display_name} version={photo} className="size-24 rounded-2xl" />
        <div className="space-y-2">
          <h3 className="text-xl">Their photograph</h3>
          <label className="btn-ghost">
            Choose a photograph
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
      </section>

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

      </div>
      <div className="space-y-4">
      {cloning && <TheirVoice profile={profile} onChange={onChange} />}

      <section className="panel space-y-3">
        <h3 className="text-xl">Delete everything</h3>
        <p className="text-sm text-sepia">Removes this person’s recordings, memories, voice and audio. This cannot be undone.</p>
        <button
          className="btn-ghost"
          disabled={!!busy}
          onClick={() => {
            if (prompt(`Type "${profile.display_name}" to delete everything`) !== profile.display_name) return;
            setBusy("Deleting…");
            api(`/profiles/${id}`, "DELETE")
              .then(() => router.replace("/family"))
              .catch((e) => { setError(message(e)); setBusy(""); });
          }}
        >
          Delete this profile
        </button>
      </section>
      </div>
      </div>
    </div>
  );
}
