"use client";

import { AnimatePresence, motion, useScroll, useSpring } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { api, message } from "@/lib/api";
import type { LifeEvent, Profile } from "@/lib/types";
import { pretty } from "./memories";
import { ErrorNote, PageHead, Skeleton } from "./ui";

const when = (e: LifeEvent) =>
  e.start_year
    ? `${e.date_certainty === "approximate" ? "Around " : ""}${e.start_year}${e.end_year && e.end_year !== e.start_year ? `–${e.end_year}` : ""}`
    : e.time_period || "Date not recorded";

/** Dates the person stated are solid; anything less is drawn differently. */
const certain = (e: LifeEvent) => !!e.start_year && e.date_certainty !== "approximate" && e.date_certainty !== "unknown";

function Line({ events }: { events: LifeEvent[] }) {
  const ref = useRef<HTMLOListElement>(null);
  const [open, setOpen] = useState("");
  const [sources, setSources] = useState<{ [memory: string]: string }>({});
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start 80%", "end 60%"] });
  const scaleY = useSpring(scrollYProgress, { stiffness: 80, damping: 24 });

  function toggle(e: LifeEvent) {
    setOpen(open === e.event_id ? "" : e.event_id);
    if (!sources[e.memory_id]) api(`/memories/${e.memory_id}`).then((m) => setSources((s) => ({ ...s, [e.memory_id]: m.summary }))).catch(() => {});
  }

  return (
    <ol ref={ref} className="relative space-y-8 pl-10">
      <span aria-hidden className="absolute bottom-0 left-3 top-0 w-px bg-line" />
      <motion.span aria-hidden className="absolute bottom-0 left-3 top-0 w-px origin-top bg-linear-to-b from-amber to-gold" style={{ scaleY }} />
      {events.map((e) => {
        const shared = events.filter((o) => o.event_id !== e.event_id && [...o.people, ...o.places].some((x) => [...e.people, ...e.places].some((y) => y.entity_id === x.entity_id)));
        return (
          <motion.li key={e.event_id} id={`event-${e.event_id}`} className="relative" initial={{ opacity: 0, x: 30 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true, margin: "-60px" }} transition={{ duration: 0.7 }}>
            <span aria-hidden className={`absolute -left-[34px] top-2 size-3.5 rounded-full ${certain(e) ? "bg-amber shadow-[0_0_16px_rgb(248_166_142/0.8)]" : "border-2 border-dashed border-sepia bg-night"}`} />
            <p className={certain(e) ? "font-serif text-3xl text-gold" : "font-serif text-2xl italic text-sepia"}>{when(e)}</p>
            <button className="mt-1 w-full cursor-pointer text-left" aria-expanded={open === e.event_id} onClick={() => toggle(e)}>
              <p className="text-lg">{e.description || e.title}</p>
              <p className="text-xs text-sepia">{e.category ? pretty(e.category) : "Life event"}{e.verification_status !== "verified" && " · not yet approved"}</p>
            </button>
            <AnimatePresence>
              {open === e.event_id && (
                <motion.div className="overflow-hidden" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}>
                  <div className="panel mt-3 space-y-3 text-sm">
                    <p className="font-serif text-xl">{e.title}</p>
                    {!certain(e) && <p className="text-amber">The exact date is not established.</p>}
                    {e.people.length > 0 && <p><span className="text-sepia">People: </span>{e.people.map((p) => p.name).join(", ")}</p>}
                    {e.places.length > 0 && <p><span className="text-sepia">Places: </span>{e.places.map((p) => p.name).join(", ")}</p>}
                    {sources[e.memory_id] && <p className="border-l-2 border-gold/50 pl-3 text-sepia">Supporting memory: {sources[e.memory_id]}</p>}
                    {shared.length > 0 && (
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sepia">Connected:</span>
                        {shared.map((o) => <button key={o.event_id} className="chip cursor-pointer" onClick={() => { toggle(o); document.getElementById(`event-${o.event_id}`)?.scrollIntoView({ behavior: "smooth", block: "center" }); }}>{when(o)} · {o.title}</button>)}
                      </div>
                    )}
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </motion.li>
        );
      })}
    </ol>
  );
}

export function Timeline({ profile }: { profile: Profile }) {
  const [events, setEvents] = useState<LifeEvent[] | null>(null);
  const [section, setSection] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ events: LifeEvent[] }>(`/timeline/${profile.profile_id}`)
      .then((t) => setEvents(t.events.filter((e) => e.verification_status !== "rejected").sort((a, b) => (a.start_year ?? 9999) - (b.start_year ?? 9999))))
      .catch((e) => setError(message(e)));
  }, [profile.profile_id]);

  const sections = [...new Set(events?.map((e) => e.category).filter(Boolean) as string[])];
  const shown = events?.filter((e) => !section || e.category === section) ?? [];

  return (
    <div className="mx-auto max-w-2xl space-y-8">
      <PageHead eyebrow="Life graph" title="A life told through time." sub="Solid points are dates they stated. Dashed points are uncertain." />
      <ErrorNote text={error} />
      {!events && !error && <Skeleton />}
      {events?.length === 0 && <p className="text-center text-sepia">No life events yet. They appear as you record stories.</p>}
      {sections.length > 1 && (
        <div className="flex flex-wrap justify-center gap-2">
          {["", ...sections].map((s) => <button key={s} className={s === section ? "btn" : "btn-ghost"} onClick={() => setSection(s)}>{s ? pretty(s) : "Whole life"}</button>)}
        </div>
      )}
      {shown.length > 0 && <Line key={section} events={shown} />}
    </div>
  );
}
