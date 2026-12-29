"use client";

import { FileText, Search } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useState } from "react";
import { api, message, peek } from "@/lib/api";
import type { LifeEvent, MemoryDetail, MemorySummary, Profile } from "@/lib/types";
import { openOriginal, WRITTEN } from "./documents";
import { Busy, ConfirmDialog, ErrorNote, Modal, PageHead, Portrait, Skeleton } from "./ui";
import { WavePlayer } from "./wave-player";

export const STATUS: { [k: string]: string } = { needs_review: "Needs review", verified: "Approved", rejected: "Rejected" };
export const pretty = (s: string) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function Detail({ summary: item, role, onChange }: { summary: MemorySummary; role: Profile["role"]; onChange: () => void }) {
  const id = item.memory_id;
  // Viewers read; editors correct and approve; only owners delete.
  const canEdit = role !== "viewer";
  const [memory, setMemory] = useState<MemoryDetail | null>(null);
  const [events, setEvents] = useState<LifeEvent[]>([]);
  const [audio, setAudio] = useState("");
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [busy, setBusy] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api<MemoryDetail>(`/memories/${id}`).then((m) => { setMemory(m); setTitle(m.title); setSummary(m.summary); }).catch((e) => setError(message(e)));
    api(`/memories/${id}/sources`).then((s) => setAudio(s.audio_url ?? "")).catch(() => {});
    api(`/memories/${id}/events`).then((r) => setEvents(r.events)).catch(() => {});
  }, [id]);

  async function act(label: string, work: () => Promise<unknown>) {
    setBusy(label);
    setError("");
    try {
      await work();
    } catch (e) {
      setError(message(e));
    }
    setBusy("");
  }

  const review = (status: "verified" | "rejected") =>
    act("Saving…", async () => {
      if (memory && (title !== memory.title || summary !== memory.summary)) await api(`/memories/${id}`, "PATCH", { title, summary });
      await api(`/memories/${id}/verify`, "POST", { reviewed: true, verification_status: status });
      onChange();
    });

  if (!memory) return error ? <ErrorNote text={error} /> : <Busy text="Opening…" />;

  const year = events.find((e) => e.start_year)?.start_year;

  return (
    <div className="space-y-6 pb-10">
      <div className="text-center">
        <p className="eyebrow">{memory.category ? pretty(memory.category) : "Memory"}{year ? ` · ${year}` : ""}</p>
        <span className="chip mt-3">{STATUS[memory.verification_status]}</span>
      </div>
      <input className="field !bg-transparent text-center font-serif !text-3xl" aria-label="Title" readOnly={!canEdit} value={title} onChange={(e) => setTitle(e.target.value)} />
      <textarea className="field font-serif !text-lg leading-relaxed" aria-label="Summary" rows={4} readOnly={!canEdit} value={summary} onChange={(e) => setSummary(e.target.value)} />

      {(memory.people.length > 0 || memory.places.length > 0) && (
        <dl className="grid gap-4 sm:grid-cols-2">
          {[["People", memory.people], ["Places", memory.places]].map(([label, list]) => (list as MemoryDetail["people"]).length > 0 && (
            <div key={label as string}>
              <dt className="eyebrow">{label as string}</dt>
              <dd className="mt-2 flex flex-wrap gap-2">{(list as MemoryDetail["people"]).map((e) => <span key={e.entity_id} className="chip">{e.name}</span>)}</dd>
            </div>
          ))}
        </dl>
      )}

      {memory.original_text && memory.source_document && (
        <section>
          <p className="eyebrow">From a document · {WRITTEN[memory.source_document.author]}</p>
          <blockquote className="mt-2 max-h-72 overflow-y-auto whitespace-pre-line border-l-2 border-gold/50 pl-4 font-serif text-lg leading-relaxed">{memory.original_text}</blockquote>
          {canEdit && <button className="btn-ghost mt-3" onClick={() => act("Opening…", () => openOriginal(memory.source_document!.recording_id))}><FileText size={15} /> See the original</button>}
        </section>
      )}
      {memory.original_text && !memory.source_document && (
        <section>
          <p className="eyebrow">In their words</p>
          <blockquote className="mt-2 border-l-2 border-gold/50 pl-4 font-serif text-xl italic leading-relaxed">{memory.original_text}</blockquote>
        </section>
      )}
      {audio && <WavePlayer src={audio} ai={false} />}
      {(memory.uncertainties?.length ?? 0) > 0 && <p className="text-sm text-amber">Please check: {memory.uncertainties!.join("; ")}</p>}

      {canEdit && <div className="flex flex-wrap justify-center gap-2">
        <button className="btn" disabled={!!busy} onClick={() => review("verified")}>Approve</button>
        <button className="btn-ghost" disabled={!!busy} onClick={() => review("rejected")}>Reject</button>
        {role === "owner" && <button className="btn-ghost" disabled={!!busy} onClick={() => setConfirmDelete(true)}>Delete</button>}
      </div>}
      {busy && <Busy text={busy} />}
      <ErrorNote text={error} />
      <ConfirmDialog
        open={confirmDelete}
        title="Delete this memory?"
        message={`This removes the extracted memory from the archive. The original ${memory.source_document ? "document" : "recording"} is kept.`}
        confirmLabel="Delete memory"
        danger
        busy={busy === "Deleting…"}
        onClose={() => setConfirmDelete(false)}
        onConfirm={() => {
          act("Deleting…", async () => {
            try {
              await api(`/memories/${id}`, "DELETE");
              onChange();
            } finally {
              setConfirmDelete(false);
            }
          });
        }}
      />
    </div>
  );
}

type Item = MemorySummary & { year: number | null; period: string | null };

export const memoryPaths = (pid: string) => [`/memories?profile_id=${pid}&limit=100`, `/timeline/${pid}`] as const;

const withYears = (memories: MemorySummary[], timeline: { events: LifeEvent[] }): Item[] =>
  memories.map((m) => {
    const event = timeline.events.find((e) => e.memory_id === m.memory_id && (e.start_year || e.time_period));
    return { ...m, year: event?.start_year ?? null, period: event?.time_period ?? null };
  });

export function Memories({ profile }: { profile: Profile }) {
  const pid = profile.profile_id;
  // What was shown here last time, if anything, so returning to the tab does not start from blank.
  const [before] = useState(() => {
    const [list, times] = memoryPaths(pid);
    const memories = peek<MemorySummary[]>(list), timeline = peek<{ events: LifeEvent[] }>(times);
    return memories && timeline ? withYears(memories, timeline) : null;
  });
  const [items, setItems] = useState<Item[] | null>(before);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [decade, setDecade] = useState("");
  const [open, setOpen] = useState<Item | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [list, times] = memoryPaths(pid);
      const [memories, timeline] = await Promise.all([api<MemorySummary[]>(list), api<{ events: LifeEvent[] }>(times)]);
      setItems(withYears(memories, timeline));
    } catch (e) {
      setError(message(e));
    }
  }, [pid]);
  useEffect(() => { load(); }, [load]);

  const decades = [...new Set(items?.flatMap((m) => (m.year ? [Math.floor(m.year / 10) * 10] : [])))].sort();
  const undated = items?.some((m) => !m.year);
  // A choice that is no longer listed (its last memory was deleted) must not keep filtering.
  const period = (decade === "none" ? decades.length && undated : decades.includes(Number(decade))) ? decade : "";
  const words = search.toLowerCase();
  const shown = items?.filter((m) =>
    (!status || m.verification_status === status) &&
    (!category || m.category === category) &&
    (!period || (period === "none" ? !m.year : m.year != null && Math.floor(m.year / 10) * 10 === Number(period))) &&
    (!words || `${m.title} ${m.summary}`.toLowerCase().includes(words)),
  );
  const categories = [...new Set(items?.map((m) => m.category).filter(Boolean) as string[])];

  return (
    <div className="space-y-4">
      <PageHead eyebrow="Memory archive" title="A library of lives." sub="Every story, with the voice and the words it came from." />

      <div className="space-y-3">
        <div>
          <label className="relative block">
            <Search size={16} className="absolute left-4 top-3.5 text-sepia" />
            <input className="field !pl-11" type="search" aria-label="Search memories" placeholder="Search memories…" value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
        </div>
        <div className={`grid gap-2 ${decades.length ? "sm:grid-cols-3" : "sm:grid-cols-2"}`}>
          <select className="field" aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            {categories.map((c) => <option key={c} value={c}>{pretty(c)}</option>)}
          </select>
          {decades.length > 0 && (
            <select className="field" aria-label="Time period" value={period} onChange={(e) => setDecade(e.target.value)}>
              <option value="">Any time</option>
              {decades.map((d) => <option key={d} value={d}>{d}s</option>)}
              {undated && <option value="none">Date not recorded</option>}
            </select>
          )}
          <select className="field" aria-label="Verification status" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Any status</option>
            {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
      </div>

      <ErrorNote text={error} />
      {!shown && !error && <Skeleton />}
      {shown?.length === 0 && <p className="text-center font-serif text-2xl text-sepia">{items?.length ? "No memory matches that." : "Nothing here yet. Record a story or add a document in the Studio to begin."}</p>}
      <motion.div layout className="grid gap-4 sm:grid-cols-2">
        <AnimatePresence initial={!before}>
          {shown?.map((m, i) => (
            <motion.button layout key={m.memory_id} onClick={() => setOpen(m)} initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, scale: 0.95 }} transition={{ delay: Math.min(i * 0.06, 0.5) }}
              className="group panel cursor-pointer text-left transition-shadow hover:shadow-[0_0_34px_rgb(248_166_142/0.18)] hover:ring-gold/40">
              <div className="flex items-center gap-3">
                <Portrait id={m.profile_id} name={profile.display_name} className="size-11 rounded-full text-[10px]" />
                <span className="text-xs text-sepia">{profile.display_name}<br />{m.year ?? m.period ?? "Date not recorded"}</span>
                <span className="chip ml-auto">{STATUS[m.verification_status]}</span>
              </div>
              <h3 className="mt-4 text-2xl leading-tight">{m.title}</h3>
              <p className="mt-2 line-clamp-3 text-sm text-sepia">{m.summary}</p>
            </motion.button>
          ))}
        </AnimatePresence>
      </motion.div>

      <Modal open={!!open} onClose={() => setOpen(null)} label={open?.title ?? "Memory"}>
        {open && <Detail summary={open} role={profile.role} onChange={() => { setOpen(null); load(); }} />}
      </Modal>
    </div>
  );
}
