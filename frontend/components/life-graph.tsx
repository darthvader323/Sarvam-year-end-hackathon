"use client";

import { MapPin, Mic, Plus, User, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { api, message, peek } from "@/lib/api";
import type { Entity, LifeEvent, Profile } from "@/lib/types";
import { pretty } from "./memories";
import { ErrorNote, Portrait, Skeleton } from "./ui";

/** One memory, gathering the events that came out of it. */
type Star = {
  id: string;
  title: string;
  lines: string[];
  category: string | null;
  year: number | null;
  when: string | null;
  approved: boolean;
  people: Entity[];
  places: Entity[];
};

const STAGES = [
  { name: "Childhood", categories: ["childhood"] },
  { name: "School & friends", categories: ["education", "friendships"] },
  { name: "Work", categories: ["career"] },
  { name: "Family & love", categories: ["family", "relationships"] },
  { name: "Traditions & turning points", categories: ["traditions", "life_milestones"] },
  { name: "Wisdom & hopes", categories: ["life_lessons", "hopes_and_aspirations"] },
];

function toStars(events: LifeEvent[], name: string): Star[] {
  // Older memories call the person "the narrator"; show their name instead.
  const named = (text: string) => text.replace(/\bthe (narrator|speaker)\b|\bPERSON_NAME\b/gi, name);
  const stars = new Map<string, Star>();
  for (const e of events) {
    const year = e.start_year;
    const star = stars.get(e.memory_id) ?? {
      id: e.memory_id, title: named(e.title), lines: [], category: e.category, year,
      when: year ? `${e.date_certainty === "approximate" ? "Around " : ""}${year}` : e.time_period,
      approved: e.verification_status === "verified", people: e.people, places: e.places,
    };
    const line = named(e.description || "");
    if (line && !star.lines.includes(line)) star.lines.push(line);
    stars.set(e.memory_id, star);
  }
  return [...stars.values()].sort((a, b) => (a.year ?? 9999) - (b.year ?? 9999));
}

function useSize() {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useEffect(() => {
    if (!ref.current) return;
    const watch = new ResizeObserver(([entry]) => setSize({ w: entry.contentRect.width, h: entry.contentRect.height }));
    watch.observe(ref.current);
    return () => watch.disconnect();
  }, []);
  return [ref, size] as const;
}

/** Spread angles apart so that neighbours never sit on top of each other. */
function spread(wanted: number[]) {
  const n = wanted.length;
  const order = wanted.map((_, i) => i).sort((a, b) => wanted[a] - wanted[b]);
  const gap = Math.min((2 * Math.PI) / Math.max(n, 1), 0.75);
  const out = [...wanted];
  for (let pass = 0; pass < 30; pass++) {
    for (let k = 0; k < n; k++) {
      const a = order[k], b = order[(k + 1) % n];
      const between = out[b] - out[a] + (k === n - 1 ? 2 * Math.PI : 0);
      if (n > 1 && between < gap) {
        out[a] -= (gap - between) / 2;
        out[b] += (gap - between) / 2;
      }
    }
  }
  return out;
}

/** Their photograph in the middle, memories around it, and the people and places those share. */
function Constellation({ profile, stars, still, selected, onSelect }: { profile: Profile; stars: Star[]; still: boolean; selected: string; onSelect: (id: string) => void }) {
  const [ref, { w, h }] = useSize();
  const [lit, setLit] = useState("");

  const entities = new Map<string, { entity: Entity; place: boolean; stars: number[] }>();
  stars.forEach((s, i) => {
    for (const [list, place] of [[s.people, false], [s.places, true]] as const) {
      for (const entity of list) {
        const node = entities.get(entity.entity_id) ?? { entity, place, stars: [] };
        node.stars.push(i);
        entities.set(entity.entity_id, node);
      }
    }
  });
  const outer = [...entities.values()];

  const starAngles = stars.map((_, i) => -Math.PI / 2 + (i * 2 * Math.PI) / stars.length + (stars.length === 2 ? Math.PI / 2 : 0));
  // A name sits in the average direction of the memories it belongs to.
  const entityAngles = spread(outer.map((n) => Math.atan2(
    n.stars.reduce((t, i) => t + Math.sin(starAngles[i]), 0),
    n.stars.reduce((t, i) => t + Math.cos(starAngles[i]), 0),
  )));

  // On a phone there is no room for a second ring: names become chips underneath.
  const narrow = w < 560;
  const cx = w / 2, cy = h / 2;
  const rx = Math.max(0, w / 2 - (narrow ? 60 : 80)), ry = Math.max(0, h / 2 - (narrow ? 45 : 30));
  const at = (angle: number, r: number) => ({ x: cx + Math.cos(angle) * rx * r, y: cy + Math.sin(angle) * ry * r });
  // Beyond a couple of dozen, alternate two rings and show titles only on demand.
  const crowded = stars.length > (narrow ? 8 : 12);
  const starAt = stars.map((_, i) => at(starAngles[i], crowded && i % 2 ? (narrow ? 0.62 : 0.42) : narrow ? 1 : 0.58));
  const entityAt = outer.map((_, i) => at(entityAngles[i], 1));

  const on = lit || selected;
  const glows = (starIndex: number) => !on || stars[starIndex].id === on || entities.get(on)?.stars.includes(starIndex);
  const glowsEntity = (i: number) => !on || outer[i].entity.entity_id === on || outer[i].stars.some((s) => stars[s].id === on);

  const chip = (n: (typeof outer)[number]) => ({
    "aria-pressed": lit === n.entity.entity_id,
    onClick: () => setLit(lit === n.entity.entity_id ? "" : n.entity.entity_id),
    onPointerEnter: (e: React.PointerEvent) => e.pointerType === "mouse" && setLit(n.entity.entity_id),
    onPointerLeave: (e: React.PointerEvent) => e.pointerType === "mouse" && setLit(""),
  });
  const chipStyle = (place: boolean) => `flex max-w-40 cursor-pointer items-center gap-1 rounded-full px-3 py-1 text-xs whitespace-nowrap ${place ? "bg-white ring-1 ring-black/25" : "bg-gold text-night"}`;

  return (
    <div className="space-y-3">
    <div ref={ref} className="relative h-[clamp(22rem,calc(100svh-21rem),34rem)] w-full sm:h-[clamp(22rem,calc(100svh-17rem),38rem)]" aria-label="Constellation of memories">
      {w > 0 && (
        <>
          <svg aria-hidden className="absolute inset-0" width={w} height={h}>
            {stars.map((s, i) => (
              <motion.line key={s.id} x1={cx} y1={cy} x2={starAt[i].x} y2={starAt[i].y} stroke="#f8a68e" strokeWidth={glows(i) ? 1.6 : 0.6} opacity={glows(i) ? 0.9 : 0.25} initial={still ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.8, delay: i * 0.06 }} />
            ))}
            {!narrow && outer.flatMap((n, i) => n.stars.map((s) => (
              <line key={`${n.entity.entity_id}-${s}`} x1={starAt[s].x} y1={starAt[s].y} x2={entityAt[i].x} y2={entityAt[i].y} stroke="#171717" strokeWidth={1} strokeDasharray="2 4" opacity={glows(s) && glowsEntity(i) ? 0.45 : 0.08} />
            )))}
          </svg>

          <div className="absolute -translate-x-1/2 -translate-y-1/2" style={{ left: cx, top: cy }}>
            <Portrait id={profile.profile_id} name={profile.display_name} className="size-20 rounded-full text-xl ring-4 ring-white shadow-[0_0_44px_rgb(248_166_142/0.65)] sm:size-24" />
          </div>

          {stars.map((s, i) => (
            <motion.button
              key={s.id}
              aria-pressed={selected === s.id}
              aria-label={s.title}
              onClick={() => onSelect(selected === s.id ? "" : s.id)}
              onPointerEnter={(e) => e.pointerType === "mouse" && setLit(s.id)}
              onPointerLeave={(e) => e.pointerType === "mouse" && setLit("")}
              className="group absolute z-10 flex -translate-x-1/2 -translate-y-1/2 cursor-pointer flex-col items-center gap-1"
              style={{ left: starAt[i].x, top: starAt[i].y, opacity: glows(i) ? 1 : 0.35 }}
              initial={still ? false : { scale: 0 }}
              animate={{ scale: 1 }}
              transition={{ delay: 0.3 + i * 0.06, type: "spring", stiffness: 260, damping: 18 }}
            >
              <span className={`size-5 rounded-full ring-4 ring-white transition group-hover:scale-125 ${s.approved ? "bg-[#f8a68e] shadow-[0_0_20px_rgb(248_166_142)]" : "border-2 border-dashed border-[#f8a68e] bg-white"}`} />
              <span className={`w-max max-w-40 rounded-2xl bg-white/90 px-3 py-1 text-center font-serif leading-tight ring-1 ring-black/10 ${narrow ? "!max-w-28 text-sm" : "!max-w-52 text-base"} ${crowded && on !== s.id ? "hidden" : "line-clamp-2"}`}>{s.title}</span>
            </motion.button>
          ))}

          {!narrow && outer.map((n, i) => {
            const Icon = n.place ? MapPin : User;
            return (
              <motion.button key={n.entity.entity_id} {...chip(n)} className={`absolute -translate-x-1/2 -translate-y-1/2 ${chipStyle(n.place)}`} style={{ left: entityAt[i].x, top: entityAt[i].y }} initial={still ? false : { opacity: 0 }} animate={{ opacity: glowsEntity(i) ? 1 : 0.3 }} transition={{ delay: 0.2 }}>
                <Icon size={11} className="shrink-0" /><span className="truncate">{n.entity.name}</span>
              </motion.button>
            );
          })}
        </>
      )}
    </div>
    {narrow && (
      <div className="flex flex-wrap justify-center gap-1.5">
        {outer.map((n, i) => {
          const Icon = n.place ? MapPin : User;
          return (
            <button key={n.entity.entity_id} {...chip(n)} className={chipStyle(n.place)} style={{ opacity: glowsEntity(i) ? 1 : 0.3 }}>
              <Icon size={11} className="shrink-0" /><span className="truncate">{n.entity.name}</span>
            </button>
          );
        })}
      </div>
    )}
    </div>
  );
}

/** Life in stages along a winding path; stages with nothing yet ask to be recorded. */
function River({ stars, still, onSelect, onRecord }: { stars: Star[]; still: boolean; onSelect: (id: string) => void; onRecord?: (topic?: string) => void }) {
  const stages = STAGES.map((s) => ({ ...s, stars: stars.filter((m) => s.categories.includes(m.category ?? "")) }));
  const elsewhere = stars.filter((m) => !STAGES.some((s) => s.categories.includes(m.category ?? "")));
  if (elsewhere.length) stages.push({ name: "Other moments", categories: [], stars: elsewhere });
  const n = stages.length;
  // The path, in a 1000 x 100 box: one gentle bend between each pair of stages.
  const x = (i: number) => ((i + 0.5) / n) * 1000;
  const y = (i: number) => (i % 2 ? 68 : 32);
  const path = stages.reduce((d, _, i) => (i === 0 ? `M0 50 C${x(0) / 2} 50 ${x(0) / 2} ${y(0)} ${x(0)} ${y(0)}` : `${d} C${(x(i - 1) + x(i)) / 2} ${y(i - 1)} ${(x(i - 1) + x(i)) / 2} ${y(i)} ${x(i)} ${y(i)}`), "");

  const card = (stage: (typeof stages)[number]) => (
    <div className="space-y-1.5">
      <h3 className="text-xl leading-tight">{stage.name}</h3>
      {stage.stars.slice(0, 3).map((m) => (
        <button key={m.id} onClick={() => onSelect(m.id)} className="block w-full cursor-pointer rounded-2xl bg-white/90 px-3 py-1.5 text-left text-xs ring-1 ring-black/10 transition hover:ring-black/40">
          {m.year && <span className="block text-[10px] tracking-[0.18em] text-sepia">{m.when}</span>}
          <span className="line-clamp-2">{m.title}</span>
        </button>
      ))}
      {stage.stars.length > 3 && <p className="text-xs text-sepia">and {stage.stars.length - 3} more in the Archive</p>}
      {!stage.stars.length && !onRecord && <p className="text-xs text-sepia">Nothing recorded yet</p>}
      {!stage.stars.length && onRecord && (
        <button onClick={() => onRecord(stage.categories[0])} className="flex w-full cursor-pointer items-center justify-center gap-1.5 rounded-2xl border border-dashed border-black/25 px-3 py-2 text-xs text-sepia transition hover:border-black/60 hover:text-ivory">
          <Mic size={12} /> Record a story
        </button>
      )}
    </div>
  );

  return (
    <>
      {/* Wide screens: the river runs across, stages taking turns above and below it. */}
      <div className="hidden h-[clamp(22rem,calc(100svh-17rem),34rem)] grid-rows-[1fr_6rem_1fr] md:grid">
        <div className="grid items-end gap-2" style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }}>
          {stages.map((s, i) => <div key={s.name} className="text-center">{i % 2 === 0 && card(s)}</div>)}
        </div>
        <div className="relative">
          <svg aria-hidden className="absolute inset-0 size-full" viewBox="0 0 1000 100" preserveAspectRatio="none">
            <motion.path d={path} fill="none" stroke="#fbd5c9" strokeWidth={14} strokeLinecap="round" vectorEffect="non-scaling-stroke" initial={still ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.4 }} />
            <path d={path} fill="none" stroke="#f8a68e" strokeWidth={2} strokeDasharray="6 8" vectorEffect="non-scaling-stroke" />
          </svg>
          {stages.map((s, i) => (
            <span key={s.name} aria-hidden className={`absolute size-5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-4 ring-white ${s.stars.length ? "bg-gold" : "border-2 border-dashed border-sepia bg-white"}`} style={{ left: `${x(i) / 10}%`, top: `${y(i)}%` }} />
          ))}
        </div>
        <div className="grid items-start gap-2" style={{ gridTemplateColumns: `repeat(${n}, minmax(0, 1fr))` }}>
          {stages.map((s, i) => <div key={s.name} className="text-center">{i % 2 === 1 && card(s)}</div>)}
        </div>
      </div>

      {/* Phones: the river runs downwards. */}
      <ol className="space-y-5 md:hidden">
        {stages.map((s) => (
          <li key={s.name} className="relative pl-9 before:absolute before:top-1 before:-bottom-6 before:left-2.5 before:w-1.5 before:rounded-full before:bg-[#fbd5c9] last:before:bottom-0">
            <span aria-hidden className={`absolute top-1 left-1 size-4 rounded-full ring-4 ring-white ${s.stars.length ? "bg-gold" : "border-2 border-dashed border-sepia bg-white"}`} />
            {card(s)}
          </li>
        ))}
      </ol>
    </>
  );
}

function Detail({ star, onClose }: { star: Star; onClose: () => void }) {
  return (
    <motion.div role="dialog" aria-label={star.title} className="panel fixed inset-x-4 bottom-4 z-40 mx-auto !bg-white max-h-[60svh] max-w-md space-y-2 overflow-y-auto !p-5 shadow-2xl" initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 30 }}>
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-2xl leading-tight">{star.title}</h3>
        <button className="btn-ghost !size-8 shrink-0 !p-0" aria-label="Close" onClick={onClose}><X size={15} /></button>
      </div>
      <p className="text-xs text-sepia">
        {[star.when, star.category && pretty(star.category), !star.approved && "not yet approved"].filter(Boolean).join(" · ")}
      </p>
      {star.lines.map((line) => <p key={line} className="text-sm">{line}</p>)}
      {[...star.people, ...star.places].length > 0 && (
        <p className="flex flex-wrap gap-1.5">{[...star.people, ...star.places].map((e) => <span key={e.entity_id} className="chip">{e.name}</span>)}</p>
      )}
    </motion.div>
  );
}

const shownEvents = (t: { events: LifeEvent[] }) => t.events.filter((e) => e.verification_status !== "rejected");

export function LifeGraph({ profile, onRecord }: { profile: Profile; onRecord?: (topic?: string) => void }) {
  const path = `/timeline/${profile.profile_id}`;
  const [before] = useState(() => peek<{ events: LifeEvent[] }>(path));
  const [events, setEvents] = useState<LifeEvent[] | null>(() => (before ? shownEvents(before) : null));
  const [view, setView] = useState<"stars" | "river">("stars");
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ events: LifeEvent[] }>(path)
      .then((t) => setEvents(shownEvents(t)))
      .catch((e) => setError(message(e)));
  }, [path]);

  const stars = toStars(events ?? [], profile.display_name);
  const star = stars.find((s) => s.id === selected);

  return (
    <div className="space-y-3">
      <div role="group" aria-label="View" className="mx-auto flex w-fit gap-1 rounded-full bg-white/85 p-1 ring-1 ring-black/10">
        {([["stars", "Constellation"], ["river", "River of life"]] as const).map(([key, label]) => (
          <button key={key} aria-pressed={view === key} onClick={() => { setView(key); setSelected(""); }} className={`cursor-pointer rounded-full px-5 py-1.5 text-sm transition-colors ${view === key ? "bg-gold text-night" : "text-sepia hover:text-ivory"}`}>
            {label}
          </button>
        ))}
      </div>
      <ErrorNote text={error} />
      {!events && !error && <Skeleton />}
      {events && !stars.length && (
        <div className="space-y-3 pt-6 text-center">
          <p className="font-serif text-2xl text-sepia">No stars yet. Each story you record adds one.</p>
          {onRecord && <button className="btn" onClick={() => onRecord()}><Plus size={14} /> Record a story</button>}
        </div>
      )}
      {stars.length > 0 && view === "stars" && <Constellation profile={profile} stars={stars} still={!!before} selected={selected} onSelect={setSelected} />}
      {stars.length > 0 && view === "river" && <River stars={stars} still={!!before} onSelect={setSelected} onRecord={onRecord} />}
      <AnimatePresence>{star && <Detail key={star.id} star={star} onClose={() => setSelected("")} />}</AnimatePresence>
    </div>
  );
}
