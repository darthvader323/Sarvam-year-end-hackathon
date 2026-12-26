"use client";

import { Archive, Clapperboard, Headphones, MessageCircle, Mic, Settings as Cog, Waypoints } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Ask } from "@/components/ask";
import { Cinema } from "@/components/cinema";
import { HandsBackdrop } from "@/components/hands-hero";
import { Keepsakes } from "@/components/keepsakes";
import { Memories } from "@/components/memories";
import { RecentMemories } from "@/components/recent";
import { Record } from "@/components/record";
import { Settings } from "@/components/settings";
import { Timeline } from "@/components/timeline";
import { ErrorNote, Portrait, Shell, Skeleton } from "@/components/ui";
import { api, message } from "@/lib/api";
import type { Profile } from "@/lib/types";

const TABS = { Studio: Mic, Archive, "Life Graph": Waypoints, Ask: MessageCircle, Keepsakes: Headphones, Cinema: Clapperboard, Settings: Cog };
type Tab = keyof typeof TABS;

function Person() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [people, setPeople] = useState<Profile[]>([]);
  const [tab, setTab] = useState<Tab>("Studio");
  const [error, setError] = useState("");
  // Counts changes made in Settings, so the photograph is fetched again only then.
  const [photo, setPhoto] = useState(0);

  const reload = useCallback(() => {
    api<Profile>(`/profiles/${id}`).then(setProfile).catch((e) => setError(message(e)));
  }, [id]);
  // Also on each tab change: saving a story can grant a permission the other tabs show.
  useEffect(reload, [reload, tab]);
  useEffect(() => { api<Profile[]>("/profiles?limit=100").then(setPeople).catch(() => {}); }, []);
  useEffect(() => {
    const wanted = new URLSearchParams(location.search).get("tab");
    if (wanted && wanted in TABS) setTab(wanted as Tab);
  }, []);

  if (error) return <ErrorNote text={error} />;
  if (!profile) return <Skeleton />;

  return (
    <div className="space-y-8">
      <div className="group flex flex-wrap items-center gap-4">
        <Portrait version={photo} id={id} name={profile.display_name} className="size-16 rounded-2xl" />
        <div className="mr-auto">
          <h1 className="text-4xl leading-none">{profile.display_name}</h1>
          {profile.description && <p className="text-sm text-gold">{profile.description}</p>}
        </div>
        {people.length > 1 && tab !== "Cinema" && (
          <select className="field !w-auto" aria-label="Switch profile" value={id} onChange={(e) => router.push(`/family/${e.target.value}?tab=${encodeURIComponent(tab)}`)}>
            {people.map((p) => <option key={p.profile_id} value={p.profile_id}>{p.display_name}</option>)}
          </select>
        )}
      </div>
      <RecentMemories profileId={id} refresh={tab} hidden={tab === "Archive"} onOpen={() => setTab("Archive")} />
      <nav className="sticky top-2 z-30 flex w-fit max-w-full gap-1 overflow-x-auto rounded-full bg-white/85 p-1.5 ring-1 ring-black/5 backdrop-blur">
        {(Object.keys(TABS) as Tab[]).map((t) => {
          const Icon = TABS[t];
          return (
            <button key={t} aria-current={t === tab} onClick={() => setTab(t)} className={`relative flex shrink-0 cursor-pointer items-center gap-2 rounded-full px-4 py-2 text-sm transition-colors ${t === tab ? "text-night" : "text-sepia hover:text-ivory"}`}>
              {t === tab && <motion.span layoutId="tab" className="absolute inset-0 rounded-full bg-gold" />}
              <Icon size={15} className="relative" /><span className="relative">{t}</span>
            </button>
          );
        })}
      </nav>
      <AnimatePresence mode="wait">
        <motion.div key={tab} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0, transitionEnd: { transform: "none" } }} exit={{ opacity: 0 }} transition={{ duration: 0.4 }}>
          {tab === "Studio" && <Record profile={profile} onDone={() => setTab("Archive")} />}
          {tab === "Archive" && <Memories profile={profile} />}
          {tab === "Life Graph" && <Timeline profile={profile} />}
          {tab === "Ask" && <Ask profile={profile} />}
          {tab === "Keepsakes" && <Keepsakes profile={profile} onChange={reload} />}
          {tab === "Cinema" && <Cinema profile={profile} />}
          {tab === "Settings" && <Settings profile={profile} onChange={() => { setPhoto((v) => v + 1); reload(); }} />}
        </motion.div>
      </AnimatePresence>
    </div>
  );
}

export default function Page() {
  const { id } = useParams<{ id: string }>();
  // A fresh page for each person, so nothing carries over when switching.
  return (
    <Shell>
      <HandsBackdrop faint />
      <div className="relative"><Person key={id} /></div>
    </Shell>
  );
}
