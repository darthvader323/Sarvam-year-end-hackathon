"use client";

import { FileText, Trash2, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, LANGUAGES, message, waitForJob } from "@/lib/api";
import type { DocumentItem, Profile } from "@/lib/types";
import { Busy, ConfirmDialog, ErrorNote, Modal } from "./ui";

export const WRITTEN = { them: "Written by them", about: "Written about them", record: "Official record" } as const;
const WRITING = { printed: "Printed", handwritten: "Handwritten", mixed: "Both" } as const;
const MAX_MB = 15;

/** Open the original file in a new tab. */
export async function openOriginal(id: string) {
  const tab = window.open("", "_blank"); // opened now, while the click still counts
  try {
    const { file_url } = await api(`/documents/${id}/file`);
    if (tab) tab.location.href = file_url;
    else window.location.href = file_url;
  } catch (e) {
    tab?.close();
    throw e;
  }
}

function Choice<K extends string>({ label, options, value, onChange }: { label: string; options: Record<K, string>; value: K; onChange: (k: K) => void }) {
  return (
    <fieldset>
      <legend className="eyebrow mb-2">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {(Object.keys(options) as K[]).map((k) => (
          <button type="button" key={k} aria-pressed={value === k} onClick={() => onChange(k)} className={value === k ? "btn" : "btn-ghost"}>{options[k]}</button>
        ))}
      </div>
    </fieldset>
  );
}

function statusOf(d: DocumentItem) {
  if (d.memory_count) return `In their story · ${d.memory_count} ${d.memory_count === 1 ? "memory" : "memories"}`;
  if (d.status === "failed") return "Could not be read";
  if (d.status === "uploaded" || d.status === "transcribing") return "Being read…";
  if (d.status === "extracting") return "Finding memories…";
  if (d.status === "deleting") return "Being deleted…";
  if (d.status === "processed") return "Nothing about their life was found";
  return "Ready for you to check";
}

function Panel({ profile, onChange }: { profile: Profile; onChange: () => void }) {
  const pid = profile.profile_id;
  const name = profile.display_name;
  const [items, setItems] = useState<DocumentItem[] | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [author, setAuthor] = useState<keyof typeof WRITTEN>("about");
  const [writing, setWriting] = useState<keyof typeof WRITING>("mixed");
  const [language, setLanguage] = useState(profile.preferred_language);
  const [review, setReview] = useState<{ doc: DocumentItem; text: string; original: string } | null>(null);
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [doomed, setDoomed] = useState<DocumentItem | null>(null);

  const load = useCallback(async () => {
    const list = await api<DocumentItem[]>(`/documents?profile_id=${pid}`);
    setItems(list);
    return list;
  }, [pid]);
  useEffect(() => { load().catch((e) => setError(message(e))); }, [load]);

  async function act(label: string, work: () => Promise<void>) {
    setBusy(label);
    setError("");
    setNote("");
    try {
      await work();
    } catch (e) {
      setError(message(e));
      load().catch(() => {});
    }
    setBusy("");
  }

  async function check(id: string) {
    const doc = (await load()).find((d) => d.document_id === id)!;
    const t = await api(`/recordings/${id}/transcript`);
    setReview({ doc, text: t.verbatim_transcript, original: t.verbatim_transcript });
  }

  const add = () =>
    act("Reading the document. This can take a minute…", async () => {
      if (!file) return;
      if (file.size > MAX_MB * 1024 * 1024) throw new Error(`Please choose a file under ${MAX_MB} MB.`);
      const query = new URLSearchParams({ profile_id: pid, author, language, writing, title: title.trim() || file.name.replace(/\.[^.]+$/, "").slice(0, 120) });
      const made = await api(`/documents?${query}`, "POST", new Blob([file], { type: file.type || "application/octet-stream" }));
      setFile(null);
      setTitle("");
      await load();
      await waitForJob(made.job_id);
      await check(made.document_id);
    });

  const keep = () =>
    act("Finding the memories in it…", async () => {
      if (!review) return;
      const id = review.doc.document_id;
      if (review.text.trim() !== review.original.trim()) await api(`/recordings/${id}/transcript`, "POST", { text: review.text });
      const latest = await api(`/recordings/${id}/transcript`);
      const job = await api(`/recordings/${id}/extract-memories`, "POST", { transcript_id: latest.transcript_id });
      const result = await waitForJob(job.job_id);
      setReview(null);
      await load();
      onChange();
      setNote(result.memory_count
        ? `${result.memory_count} ${result.memory_count === 1 ? "memory is" : "memories are"} waiting in the Archive for your approval.`
        : `Nothing about ${name}’s life was found in it.`);
    });

  const remove = (d: DocumentItem) =>
    act("Deleting…", async () => {
      const job = await api(`/documents/${d.document_id}`, "DELETE");
      await waitForJob(job.job_id);
      await load();
      onChange();
    });

  if (review)
    return (
      <div className="space-y-4 pb-8">
        <div className="text-center">
          <p className="eyebrow">{WRITTEN[review.doc.author]}</p>
          <h2 className="mt-1 text-3xl">Check the words</h2>
          <p className="mx-auto mt-1 max-w-md text-sm text-sepia">Reading can make mistakes, especially with handwriting. Correct anything wrong before it joins {name}’s story.</p>
        </div>
        {review.doc.hidden_numbers > 0 && <p className="text-center text-sm text-amber">{review.doc.hidden_numbers} identity or account {review.doc.hidden_numbers === 1 ? "number was" : "numbers were"} hidden.</p>}
        {review.doc.partial && <p className="text-center text-sm text-amber">Some of this document could not be read.</p>}
        <textarea className="field font-serif !text-lg leading-relaxed" aria-label="Text of the document" rows={11} value={review.text} onChange={(e) => setReview({ ...review, text: e.target.value })} />
        <div className="flex flex-wrap justify-center gap-2">
          <button className="btn" disabled={!!busy || !review.text.trim()} onClick={keep}>Add to their story</button>
          <button className="btn-ghost" disabled={!!busy} onClick={() => act("Opening…", () => openOriginal(review.doc.document_id))}>See the original</button>
          <button className="btn-ghost" disabled={!!busy} onClick={() => setReview(null)}>Not now</button>
        </div>
        {busy && <Busy text={busy} />}
        <ErrorNote text={error} />
      </div>
    );

  return (
    <div className="space-y-5 pb-8">
      <div className="text-center">
        <h2 className="text-3xl">Documents</h2>
        <p className="mt-1 text-sm text-sepia">Letters, diaries, certificates and notes about {name}.</p>
      </div>

      <div className="panel space-y-4">
        <label className="btn-ghost w-full cursor-pointer !py-4">
          <Upload size={16} /> {file ? file.name : "Choose a photo or PDF"}
          <input className="sr-only" type="file" accept="image/jpeg,image/png,application/pdf" disabled={!!busy} onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = ""; }} />
        </label>
        {file && (
          <>
            <Choice label="Who wrote it?" options={WRITTEN} value={author} onChange={setAuthor} />
            <Choice label="The writing is" options={WRITING} value={writing} onChange={setWriting} />
            <div className="grid gap-2 sm:grid-cols-2">
              <select className="field" aria-label="Language of the document" value={language} onChange={(e) => setLanguage(e.target.value)}>
                {LANGUAGES.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
              <input className="field" aria-label="Name for this document" placeholder="Name it (optional)" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
            </div>
            <p className="text-xs text-sepia">Sarvam reads the file. ID and account numbers are hidden in the text; the original stays private, visible to owners and editors.</p>
            <button className="btn w-full" disabled={!!busy} onClick={add}>Read it</button>
          </>
        )}
      </div>

      {busy && <Busy text={busy} />}
      {note && <p role="status" className="text-center text-sm">{note}</p>}
      <ErrorNote text={error} />

      <ul className="space-y-2">
        {items?.map((d) => (
          <li key={d.document_id} className="panel flex flex-wrap items-center gap-3 !py-3">
            <FileText size={18} className="text-gold" />
            <div className="mr-auto min-w-0">
              <p className="truncate font-serif text-lg">{d.title}</p>
              <p className="text-xs text-sepia">{WRITTEN[d.author]} · {statusOf(d)}</p>
            </div>
            {!d.memory_count && (d.status === "transcribed" || d.status === "processed") && <button className="btn" disabled={!!busy} onClick={() => act("Opening…", () => check(d.document_id))}>Check</button>}
            {d.status === "failed" && <button className="btn-ghost" disabled={!!busy} onClick={() => act("Reading again…", async () => {
              // Reading failed: read again. If reading worked and finding memories failed, the words are still there.
              const made = await api(`/documents/${d.document_id}/read`, "POST").catch(() => null);
              if (made) await waitForJob(made.job_id);
              await check(d.document_id);
            })}>Try again</button>}
            <button className="btn-ghost" disabled={!!busy} onClick={() => act("Opening…", () => openOriginal(d.document_id))}>Original</button>
            <button className="btn-ghost !size-10 !p-0" aria-label={`Delete ${d.title}`} title="Delete" disabled={!!busy} onClick={() => setDoomed(d)}><Trash2 size={15} /></button>
          </li>
        ))}
      </ul>
      {items?.length === 0 && <p className="text-center text-sm text-sepia">No documents yet.</p>}
      <ConfirmDialog
        open={!!doomed}
        title="Delete this document?"
        message={doomed?.memory_count ? "The document and the memories made from it are deleted for good." : "The document is deleted for good."}
        confirmLabel="Delete document"
        danger
        onClose={() => setDoomed(null)}
        onConfirm={() => {
          const d = doomed!;
          setDoomed(null);
          remove(d);
        }}
      />
    </div>
  );
}

export function Documents({ profile, onChange }: { profile: Profile; onChange: () => void }) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  return (
    <>
      <button className="btn-ghost shrink-0" onClick={() => setOpen(true)}><FileText size={15} /> Documents</button>
      <Modal open={open} onClose={close} label="Documents">
        <Panel profile={profile} onChange={onChange} />
      </Modal>
    </>
  );
}
