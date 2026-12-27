"use client";

import { useEffect, useState } from "react";
import { api, message } from "@/lib/api";
import type { Role } from "@/lib/types";
import { ROLES } from "./family-access";
import { ErrorNote } from "./ui";

type Invite = { invite_id: string; person: string; role: Role; invited_by: string | null };

/** Invitations waiting for you, with the choice to accept or decline. */
export function Invitations({ onJoined }: { onJoined: () => void }) {
  const [invites, setInvites] = useState<Invite[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    api<Invite[]>("/invites").then(setInvites).catch(() => {});
  }, []);

  async function answer(invite: Invite, choice: "accept" | "decline") {
    setBusy(invite.invite_id);
    setError("");
    try {
      await api(`/invites/${invite.invite_id}/${choice}`, "POST");
      setInvites((list) => list.filter((i) => i.invite_id !== invite.invite_id));
      if (choice === "accept") onJoined();
    } catch (e) {
      setError(message(e));
    }
    setBusy("");
  }

  if (!invites.length) return null;
  return (
    <section aria-label="Invitations" className="mx-auto w-full max-w-xl space-y-2">
      <ErrorNote text={error} />
      {invites.map((i) => (
        <div key={i.invite_id} className="panel flex flex-wrap items-center gap-3 !p-4">
          <p className="mr-auto min-w-0 text-sm">
            {i.invited_by ?? "Someone in your family"} invited you to <strong>{i.person}</strong>&rsquo;s archive as {ROLES[i.role][0].toLowerCase()}.
            <span className="block text-xs text-sepia">You {ROLES[i.role][1].replace("also ", "")}.</span>
          </p>
          <button className="btn" disabled={!!busy} onClick={() => answer(i, "accept")}>Accept</button>
          <button className="btn-ghost" disabled={!!busy} onClick={() => answer(i, "decline")}>Decline</button>
        </div>
      ))}
    </section>
  );
}
