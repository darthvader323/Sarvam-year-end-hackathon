"use client";

import { Copy, LogOut, Mail, Send, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, message } from "@/lib/api";
import type { Profile, Role } from "@/lib/types";
import { ConfirmDialog, ErrorNote, Skeleton } from "./ui";

type Invitation = { email: string; email_sent: boolean; subject: string; message: string };
type Member = { id: string; email: string | null; role: Role; status: "joined" | "invited"; you: boolean };

export const ROLES: Record<Role, [string, string]> = {
  viewer: ["Viewer", "can read, listen and talk"],
  editor: ["Editor", "can also record stories and approve memories"],
  owner: ["Owner", "can also manage family, permissions and deletion"],
};

/** Who else in the family may open this person's archive. */
export function FamilyAccess({ profile }: { profile: Profile }) {
  const router = useRouter();
  const base = `/profiles/${profile.profile_id}/members`;
  const owner = profile.role === "owner";
  const [members, setMembers] = useState<Member[] | null>(null);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("viewer");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<Invitation | null>(null);
  const [copied, setCopied] = useState(false);
  const [pendingRemove, setPendingRemove] = useState<Member | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api<{ members: Member[] }>(base).then((r) => setMembers(r.members)).catch((e) => setError(message(e)));
  }, [base]);
  useEffect(load, [load]);

  async function act(work: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    setSent(null);
    setCopied(false);
    try {
      await work();
    } catch (e) {
      setError(message(e));
    }
    setBusy(false);
    load();
  }

  const invite = (e: React.FormEvent) => {
    e.preventDefault();
    act(async () => {
      setSent(await api<Invitation>(base, "POST", { email: email.trim(), role }));
      setEmail("");
    });
  };

  async function confirmRemove() {
    if (!pendingRemove) return;
    const m = pendingRemove;
    await act(async () => {
      try {
        await api(`${base}/${m.id}`, "DELETE");
        if (m.you) router.replace("/family");
      } finally {
        setPendingRemove(null);
      }
    });
  }

  return (
    <section className="panel space-y-3">
      <h3 className="text-xl">{owner ? "Family who can open this" : "Your access"}</h3>
      {owner && (
        <form onSubmit={invite} className="flex flex-wrap gap-2">
          <input className="field min-w-0 flex-1" type="email" required maxLength={254} placeholder="Their email" aria-label="Their email" value={email} onChange={(e) => setEmail(e.target.value)} />
          <select className="field !w-auto" aria-label="Their role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {Object.entries(ROLES).map(([key, [label]]) => <option key={key} value={key}>{label}</option>)}
          </select>
          <button className="btn" disabled={busy || !email.trim()}><Send size={14} /> Invite</button>
          <p className="w-full text-xs text-sepia">{ROLES[role][0]}: {ROLES[role][1]}.</p>
        </form>
      )}
      {sent && (
        <div role="status" className="space-y-2 rounded-2xl bg-white/80 p-3 text-sm ring-1 ring-black/10">
          {sent.email_sent ? (
            <p>An invitation email is on its way to {sent.email}. They choose whether to accept.</p>
          ) : (
            <>
              <p>The invitation is waiting for {sent.email}, but no email was sent. Send them the link yourself:</p>
              <div className="flex flex-wrap gap-2">
                <a className="btn-ghost" href={`mailto:${sent.email}?subject=${encodeURIComponent(sent.subject)}&body=${encodeURIComponent(sent.message)}`}><Mail size={14} /> Write the email</a>
                <button type="button" className="btn-ghost" onClick={() => navigator.clipboard.writeText(sent.message).then(() => setCopied(true))}><Copy size={14} /> {copied ? "Copied" : "Copy invitation"}</button>
              </div>
            </>
          )}
        </div>
      )}
      <ErrorNote text={error} />
      {!members && !error && <Skeleton rows={1} />}
      <ul className="divide-y divide-line">
        {members?.map((m) => (
          <li key={m.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
            <span className="mr-auto min-w-0 truncate">
              {m.email ?? "Account owner"}
              {m.you && <span className="chip ml-2">You</span>}
              {m.status === "invited" && <span className="chip ml-2">Invited</span>}
            </span>
            {owner ? (
              <select className="field !w-auto !py-1.5 !text-xs" aria-label={`Role of ${m.email ?? "account owner"}`} disabled={busy} value={m.role} onChange={(e) => act(() => api(`${base}/${m.id}`, "PATCH", { role: e.target.value }))}>
                {Object.entries(ROLES).map(([key, [label]]) => <option key={key} value={key}>{label}</option>)}
              </select>
            ) : (
              <span className="text-xs text-sepia">{ROLES[m.role][0]}: {ROLES[m.role][1]}</span>
            )}
            {(owner || m.you) && (
              <button className="btn-ghost !size-8 !p-0" disabled={busy} aria-label={m.you ? "Leave" : `Remove ${m.email ?? "account owner"}`} title={m.you ? "Leave" : "Remove"} onClick={() => setPendingRemove(m)}>
                {m.you ? <LogOut size={14} /> : <Trash2 size={14} />}
              </button>
            )}
          </li>
        ))}
      </ul>
      <ConfirmDialog
        open={!!pendingRemove}
        title={
          pendingRemove?.you
            ? "Leave this archive?"
            : pendingRemove?.status === "invited"
              ? "Cancel invitation?"
              : "Remove family member?"
        }
        message={
          pendingRemove?.you
            ? "You will lose access to this family archive until someone invites you again."
            : pendingRemove?.status === "invited"
              ? `The pending invitation for ${pendingRemove.email} will be cancelled.`
              : `${pendingRemove?.email ?? "This person"} will lose access to this archive immediately.`
        }
        confirmLabel={
          pendingRemove?.you
            ? "Leave archive"
            : pendingRemove?.status === "invited"
              ? "Cancel invitation"
              : "Remove"
        }
        danger
        busy={busy}
        onClose={() => setPendingRemove(null)}
        onConfirm={confirmRemove}
      />
    </section>
  );
}
