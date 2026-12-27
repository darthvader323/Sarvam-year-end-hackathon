"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { HandsBackdrop } from "@/components/hands-hero";
import { ErrorNote } from "@/components/ui";
import { supabase } from "@/lib/api";

export default function Login() {
  const router = useRouter();
  const [mode, setMode] = useState<"in" | "up" | "forgot">("in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [google, setGoogle] = useState(false);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => data.session && router.replace("/family"));
    // Offer Google only when this Supabase project actually has it switched on.
    fetch(`${process.env.NEXT_PUBLIC_SUPABASE_URL}/auth/v1/settings`, { headers: { apikey: process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY! } })
      .then((r) => r.json())
      .then((s) => setGoogle(!!s.external?.google))
      .catch(() => {});
  }, [router]);

  function show(next: typeof mode) {
    setMode(next);
    setError("");
    setNote("");
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    setNote("");
    if (mode === "forgot") {
      const { error } = await supabase.auth.resetPasswordForEmail(email, { redirectTo: `${location.origin}/reset` });
      setBusy(false);
      if (error) setError(error.message);
      // Worded so it does not reveal whether an account exists.
      else setNote("If there is an account for that email, a reset link is on its way. Check your inbox and spam folder.");
      return;
    }
    const { data, error } = mode === "in" ? await supabase.auth.signInWithPassword({ email, password }) : await supabase.auth.signUp({ email, password });
    setBusy(false);
    // With email confirmation on, Supabase reports an existing account as a user with no sign-in methods.
    const taken = mode === "up" && (error ? /already (been )?registered|already exists/i.test(error.message) : data.user?.identities?.length === 0);
    if (taken) setError("An account with this email already exists. Sign in instead, or reset your password.");
    else if (error) setError(error.message);
    else if (data.session) router.replace("/family");
    else setNote("Check your email to confirm your account, then sign in.");
  }

  return (
    <main className="relative grid min-h-screen place-items-center overflow-hidden px-4 py-12">
      <HandsBackdrop />
      <motion.div className="relative z-10 w-full max-w-sm text-center" initial={{ opacity: 0, y: 24 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7 }}>
        <Link href="/" className="eyebrow">The Last Human</Link>
        <AnimatePresence mode="wait">
          <motion.h1 key={mode} className="mt-4 text-5xl" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            {mode === "in" ? "Welcome back." : mode === "up" ? "Begin your family's archive." : "Reset your password."}
          </motion.h1>
        </AnimatePresence>
        <form onSubmit={submit} className="panel mt-8 space-y-3 text-left">
          <input className="field" type="email" required autoComplete="email" placeholder="Email" aria-label="Email" value={email} onChange={(e) => setEmail(e.target.value)} />
          {mode === "forgot" ? (
            <p className="text-sm text-sepia">Enter your email and we will send you a link to choose a new password.</p>
          ) : (
            <input className="field" type="password" required minLength={6} autoComplete={mode === "in" ? "current-password" : "new-password"} placeholder="Password" aria-label="Password" value={password} onChange={(e) => setPassword(e.target.value)} />
          )}
          {mode === "in" && (
            <button type="button" className="block w-full cursor-pointer text-right text-sm text-gold underline-offset-4 hover:underline" onClick={() => show("forgot")}>Forgot password?</button>
          )}
          <ErrorNote text={error} />
          {note && <p className="text-sm text-ivory">{note}</p>}
          <button className="btn w-full" disabled={busy}>{mode === "in" ? "Sign in" : mode === "up" ? "Create account" : "Send reset link"}</button>
          {google && mode !== "forgot" && (
            <button type="button" className="btn-ghost w-full" onClick={() => supabase.auth.signInWithOAuth({ provider: "google", options: { redirectTo: `${location.origin}/family` } })}>Continue with Google</button>
          )}
          <button type="button" className="w-full cursor-pointer text-sm text-sepia underline underline-offset-4" onClick={() => show(mode === "in" ? "up" : "in")}>
            {mode === "in" ? "New here? Create an account" : mode === "up" ? "Already have an account? Sign in" : "Back to sign in"}
          </button>
        </form>
      </motion.div>
    </main>
  );
}
