"use client";

import { Headphones } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { LifeEvent, MemorySummary } from "@/lib/types";

type Recent = MemorySummary & { when: string | null };

/** This person's three newest memories. Each one opens the archive. */
export function RecentMemories({ profileId, refresh, hidden, onOpen }: { profileId: string; refresh: string; hidden: boolean; onOpen: () => void }) {
  const [items, setItems] = useState<Recent[]>([]);
  useEffect(() => {
    Promise.all([
      api<MemorySummary[]>(`/memories?profile_id=${profileId}&limit=10`),
      api<{ events: LifeEvent[] }>(`/timeline/${profileId}`),
    ])
      .then(([memories, timeline]) => setItems(
        memories
          .filter((m) => m.verification_status !== "rejected")
          .sort((a, b) => b.created_at.localeCompare(a.created_at))
          .slice(0, 3)
          .map((m) => {
            const event = timeline.events.find((e) => e.memory_id === m.memory_id && (e.start_year || e.time_period));
            return { ...m, when: event?.start_year ? String(event.start_year) : event?.time_period ?? null };
          }),
      ))
      .catch(() => {});
    // The boxes stay on screen while newer ones are fetched.
  }, [profileId, refresh]);

  if (hidden || !items.length) return null;
  return (
    <section aria-label="Recently preserved" className="grid gap-3 sm:grid-cols-3">
      {items.map((m) => (
        <button key={m.memory_id} onClick={onOpen} className="min-w-0 cursor-pointer rounded-2xl bg-white/85 px-4 py-2 text-left ring-1 ring-black/10 backdrop-blur transition hover:ring-black/30">
          <p className="truncate text-[11px] uppercase tracking-[0.18em] text-sepia">
            <Headphones size={11} className="mr-1.5 inline" />{m.when ?? "Date not recorded"}
          </p>
          <h3 className="truncate text-xl">{m.title}</h3>
        </button>
      ))}
    </section>
  );
}
