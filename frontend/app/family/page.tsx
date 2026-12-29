"use client";

import { Plus } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { Instrument_Serif } from "next/font/google";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { HandsBackdrop } from "@/components/hands-hero";
import { Invitations } from "@/components/invitations";
import { Preserving } from "@/components/preserving";
import { ErrorNote, Modal, Portrait, Shell, Skeleton } from "@/components/ui";
import { api, LANGUAGES, message, supabase, toPortrait } from "@/lib/api";
import type { Profile } from "@/lib/types";

const display = Instrument_Serif({ subsets: ["latin"], weight: "400" });

function Family() {
  const router = useRouter();
  const [people, setPeople] = useState<Profile[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [relationship, setRelationship] = useState("");
  const [language, setLanguage] = useState("hi-IN");
  const [photo, setPhoto] = useState<File | null>(null);
  const [consent, setConsent] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    (async () => {
      // Show what was there last time at once, then refresh it.
      const { data } = await supabase.auth.getSession();
      const key = `family:${data.session?.user.id}`;
      const saved = sessionStorage.getItem(key);
      if (saved) setPeople(JSON.parse(saved));
      const list = await api<Profile[]>("/profiles?limit=100");
      setPeople(list);
      sessionStorage.setItem(key, JSON.stringify(list));
    })().catch((e) => { setError(message(e)); setPeople((now) => now ?? []); });
  }, []);
  useEffect(load, [load]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    // Long enough to be seen, even when saving is quick.
    const shown = new Promise((resolve) => setTimeout(resolve, 3500));
    try {
      const profile = await api("/profiles", "POST", { display_name: name.trim(), preferred_language: language, description: relationship.trim() || null });
      await api(`/profiles/${profile.profile_id}/consent`, "POST", { consent_type: "story_storage", granted: true });
      // The photograph is optional: a decode or upload failure must not lose the new profile.
      if (photo) {
        try {
          const portrait = await toPortrait(photo);
          await api(`/profiles/${profile.profile_id}/photo`, "POST", portrait);
        } catch {
          // Profile is already saved; the photo can be added later from Settings.
        }
      }
      await shown;
      router.push(`/family/${profile.profile_id}`);
    } catch (err) {
      setError(message(err));
      setBusy(false);
    }
  }

  const close = useCallback(() => setAdding(false), []);

  return (
    <div className="flex flex-1 flex-col justify-between gap-4">
      <section className="pt-[1svh] text-center">
        <h1 className={`text-5xl leading-[0.95] tracking-tight sm:text-[clamp(3rem,9svh,4.5rem)] ${display.className}`}>
          <span className="block">Welcome back.</span>
          <span className="block text-neutral-500">Their stories live on.</span>
        </h1>
        <p className="mx-auto mt-3 max-w-md text-sm text-neutral-500">Every memory you preserve becomes part of a story that lives on.</p>
        <button className="btn mt-4 px-7 py-3" onClick={() => setAdding(true)}>
          <Plus size={16} /> Add a family member
        </button>
      </section>
      {!adding && <ErrorNote text={error} />}
      <Invitations onJoined={load} />

      {busy && <Preserving name={name.trim()} />}

      <Modal open={adding} onClose={close} label="Add a family member">
          <form onSubmit={add} className="panel space-y-3">
            <h2 className={`text-4xl ${display.className}`}>Add a family member</h2>
            <ErrorNote text={error} />
            <div className="grid gap-3 sm:grid-cols-2">
              <input className="field" required maxLength={120} placeholder="What do you call them? e.g. Dadaji" aria-label="Name" value={name} onChange={(e) => setName(e.target.value)} />
              <input className="field" maxLength={60} placeholder="Relationship, e.g. Grandfather" aria-label="Relationship" value={relationship} onChange={(e) => setRelationship(e.target.value)} />
              <select className="field" aria-label="Language they speak" value={language} onChange={(e) => setLanguage(e.target.value)}>
                {LANGUAGES.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
              <label className="field cursor-pointer text-sepia">
                {photo ? photo.name : "Add their photograph (optional)"}
                <input type="file" accept="image/*" className="sr-only" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} />
              </label>
            </div>
            <label className="flex gap-2 text-sm">
              <input type="checkbox" className="accent-amber" required checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              This person has agreed to have their stories recorded and stored, or I am authorised to agree for them.
            </label>
            <button className="btn" disabled={busy || !consent}>Preserve their stories</button>
          </form>
      </Modal>

      <section aria-labelledby="family-title" className="space-y-2">
        <h2 id="family-title" className={`text-center text-3xl ${display.className}`}>Your Family Stories</h2>
        {people === null && <Skeleton rows={1} />}
        {people?.length === 0 && <p className="text-center text-sm text-neutral-500">No one here yet. Add the first person whose stories you want to keep.</p>}
        <div className="flex snap-x flex-col gap-4 px-1 pt-1 pb-1 sm:flex-row sm:justify-center-safe sm:overflow-x-auto">
          {people?.map((p, i) => (
            <motion.div key={p.profile_id} className="shrink-0 snap-start" initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.1, duration: 0.6 }}>
              <Link href={`/family/${p.profile_id}`} className="group relative block aspect-4/3 w-full overflow-hidden sm:aspect-4/5 sm:h-[clamp(8.5rem,27svh,19rem)] sm:w-auto rounded-3xl ring-1 ring-black/10 transition duration-300 hover:-translate-y-1 hover:shadow-xl">
                <Portrait id={p.profile_id} name={p.display_name} className="card-portrait h-full w-full text-4xl" />
                <div className="absolute inset-x-0 bottom-0 bg-linear-to-t from-black/85 to-transparent p-4 pt-12 text-white">
                  <h3 className={`text-2xl leading-none ${display.className}`}>{p.display_name}</h3>
                  {p.description && <p className="text-xs text-white/85">{p.description}</p>}
                  <p className="mt-1 text-[11px] text-white/75">
                    {p.memory_count} memories · {p.last_recorded_at ? `last recorded ${new Date(p.last_recorded_at).toLocaleDateString()}` : "no recordings yet"}
                  </p>
                </div>
              </Link>
            </motion.div>
          ))}
        </div>
      </section>
    </div>
  );
}

export default function Page() {
  return (
    <Shell fit>
      <HandsBackdrop />
      <div className="relative flex flex-1 flex-col"><Family /></div>
    </Shell>
  );
}
