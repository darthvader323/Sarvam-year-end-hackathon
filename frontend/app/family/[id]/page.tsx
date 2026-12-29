"use client";

import { Archive, ArrowLeft, MessageCircle, Mic, Settings as Cog, Waypoints } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { HandsBackdrop } from "@/components/hands-hero";
import { LifeGraph } from "@/components/life-graph";
import { Memories, memoryPaths } from "@/components/memories";
import { Record } from "@/components/record";
import { Settings } from "@/components/settings";
import { Talk } from "@/components/talk";
import { ErrorNote, Portrait, Shell, Skeleton } from "@/components/ui";
import { api, message } from "@/lib/api";
import type { Profile } from "@/lib/types";

const TABS = { Studio: Mic, Archive, "Life Graph": Waypoints, Talk: MessageCircle, Settings: Cog };
type Tab = keyof typeof TABS;

function Person() {
  const { id } = useParams<{ id: string }>();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [tab, setTab] = useState<Tab>("Studio");
  const [error, setError] = useState("");
  // Counts changes made in Settings, so the photograph is fetched again only then.
  const [photo, setPhoto] = useState(0);
  const [topic, setTopic] = useState("");

  const reload = useCallback(() => {
    api<Profile>(`/profiles/${id}`).then(setProfile).catch((e) => setError(message(e)));
  }, [id]);
  // Also on each tab change: saving a story can grant a permission the other tabs show.
  useEffect(reload, [reload, tab]);
  // Fetch the Archive and Life Graph ahead of time, so they are ready when first opened.
  useEffect(() => { memoryPaths(id).forEach((path) => api(path).catch(() => {})); }, [id]);
  useEffect(() => {
    const wanted = new URLSearchParams(location.search).get("tab");
    if (wanted && wanted in TABS) setTab(wanted as Tab);
  }, []);

  const back = <Link href="/family" className="btn-ghost"><ArrowLeft size={15} /> All family members</Link>;
  if (error) return <div className="space-y-4">{back}<ErrorNote text={error} /></div>;
  if (!profile) return <Skeleton />;

  // Viewers cannot record, so they are not shown the Studio.
  const viewer = profile.role === "viewer";
  const tabs = (Object.keys(TABS) as Tab[]).filter((t) => !(viewer && t === "Studio"));
  const current: Tab = tabs.includes(tab) ? tab : "Archive";

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-3">
        <Link href="/family" aria-label="All family members" title="All family members" className="btn-ghost !size-10 !p-0"><ArrowLeft size={17} /></Link>
        <Portrait version={photo} id={id} name={profile.display_name} className="size-11 rounded-xl text-[10px]" />
        <div className="mr-auto min-w-0">
          <h1 className="truncate text-2xl leading-none">{profile.display_name}</h1>
          {profile.description && <p className="truncate text-xs text-gold">{profile.description}</p>}
        </div>
        {/* On a phone every tab is on screen, icon above name; on wider screens, a single pill. */}
        <nav className={`grid w-full ${viewer ? "grid-cols-4" : "grid-cols-5"} gap-0.5 rounded-2xl bg-white/85 p-1 ring-1 ring-black/5 backdrop-blur sm:flex sm:w-fit sm:max-w-full sm:gap-1 sm:overflow-x-auto sm:rounded-full`}>
        {tabs.map((t) => {
          const Icon = TABS[t];
          return (
            <button key={t} aria-current={t === current} onClick={() => setTab(t)} className={`relative flex min-w-0 shrink-0 cursor-pointer flex-col items-center justify-center gap-1 rounded-xl px-0.5 py-2 text-center text-[10px] leading-tight transition-colors sm:flex-row sm:gap-2 sm:rounded-full sm:px-3.5 sm:text-sm ${t === current ? "text-night" : "text-sepia hover:text-ivory"}`}>
              {t === current && <motion.span layoutId="tab" className="absolute inset-0 rounded-xl bg-gold sm:rounded-full" />}
              <Icon size={15} className="relative" /><span className="relative">{t}</span>
            </button>
          );
        })}
        </nav>
      </div>
      <AnimatePresence mode="wait">
        <motion.div key={current} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0, transitionEnd: { transform: "none" } }} exit={{ opacity: 0 }} transition={{ duration: 0.4 }}>
          {current === "Studio" && <Record profile={profile} startTopic={topic} onDone={() => setTab("Archive")} />}
          {current === "Archive" && <Memories profile={profile} />}
          {current === "Life Graph" && <LifeGraph profile={profile} onRecord={viewer ? undefined : (t) => { setTopic(t ?? ""); setTab("Studio"); }} />}
          {current === "Talk" && <Talk profile={profile} onChange={reload} />}
          {current === "Settings" && <Settings profile={profile} onChange={() => { setPhoto((v) => v + 1); reload(); }} />}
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
