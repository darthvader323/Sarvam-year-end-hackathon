"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { HandsBackdrop } from "@/components/hands-hero";
import { Busy, ErrorNote } from "@/components/ui";
import { supabase } from "@/lib/api";

/** Where the emailed reset link lands: choose a new password. */
export default function Reset() {
  const router = useRouter();
  const [state, setState] = useState<"checking" | "ready" | "invalid">("checking");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    // An expired or already used link comes back with an error in the address.
    if (window.location.hash.includes("error=")) return setState("invalid");
    // The client signs the person in from the link before getSession resolves.
    supabase.auth.getSession().then(({ data }) => setState(data.session ? "ready" : "invalid"));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (password !== again) return setError("The two passwords do not match.");
    setBusy(true);
    const { error } = await supabase.auth.updateUser({ password });
    if (error) {
      setError(error.message);
      setBusy(false);
    } else router.replace("/family");
  }

  return (
    <main className="relative grid min-h-screen place-items-center overflow-hidden px-4 py-12">
      <HandsBackdrop />
      <div className="relative z-10 w-full max-w-sm text-center">
        <Link href="/" className="eyebrow">The Last Human</Link>
        <h1 className="mt-4 text-5xl">Choose a new password.</h1>
        <div className="panel mt-8 text-left">
          {state === "checking" && <Busy text="Checking your link…" />}
          {state === "invalid" && (
            <div className="space-y-4">
              <ErrorNote text="This reset link has expired or has already been used." />
              <Link href="/login" className="btn w-full">Request a new link</Link>
            </div>
          )}
          {state === "ready" && (
            <form onSubmit={submit} className="space-y-3">
              <input className="field" type="password" required minLength={6} autoComplete="new-password" placeholder="New password" aria-label="New password" value={password} onChange={(e) => setPassword(e.target.value)} />
              <input className="field" type="password" required minLength={6} autoComplete="new-password" placeholder="Type it again" aria-label="Confirm new password" value={again} onChange={(e) => setAgain(e.target.value)} />
              <ErrorNote text={error} />
              <button className="btn w-full" disabled={busy}>Save new password</button>
            </form>
          )}
        </div>
      </div>
    </main>
  );
}
