"use client";

import { useState } from "react";
import type { Profile } from "@/lib/types";
import { Ask } from "./ask";
import { Companion } from "./companion";

/** One place to talk: as the person, or with sourced answers about them. */
export function Talk({ profile, onChange }: { profile: Profile; onChange: () => void }) {
  const [mode, setMode] = useState<"them" | "facts">("them");
  // Once opened, a side stays mounted so its conversation is not lost by switching.
  const [factsOpened, setFactsOpened] = useState(false);
  const choices = [["them", `Talk with ${profile.display_name}`], ["facts", "Check the facts"]] as const;

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div role="group" aria-label="Kind of conversation" className="mx-auto flex w-fit max-w-full gap-1 rounded-full bg-white/85 p-1 ring-1 ring-black/10">
        {choices.map(([key, label]) => (
          <button key={key} aria-pressed={mode === key} onClick={() => { setMode(key); if (key === "facts") setFactsOpened(true); }}
            className={`min-w-0 cursor-pointer truncate rounded-full px-5 py-2 text-sm transition-colors ${mode === key ? "bg-gold text-night" : "text-sepia hover:text-ivory"}`}>
            {label}
          </button>
        ))}
      </div>
      <div hidden={mode !== "them"}><Companion profile={profile} onChange={onChange} /></div>
      {factsOpened && <div hidden={mode !== "facts"}><Ask profile={profile} /></div>}
    </div>
  );
}
