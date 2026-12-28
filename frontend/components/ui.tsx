"use client";

import { LogOut, X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api, supabase } from "@/lib/api";
import { cn } from "@/lib/utils";

export function ErrorNote({ text }: { text: string }) {
  if (!text) return null;
  return (
    <p role="alert" className="rounded-xl bg-red-50 px-4 py-3 text-sm text-red-700 ring-1 ring-red-200">
      {text}
    </p>
  );
}

export function Busy({ text }: { text: string }) {
  return (
    <p role="status" className="flex items-center gap-3 text-sm text-sepia">
      <span className="size-4 animate-spin rounded-full border-2 border-line border-t-amber" />
      {text}
    </p>
  );
}

export function Skeleton({ rows = 3, label = "Loading…" }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-3">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="shimmer h-24 rounded-3xl bg-umber/70" />)}
    </div>
  );
}

/** Fade and rise into view once. */
export function Reveal({ children, delay = 0, className }: { children: React.ReactNode; delay?: number; className?: string }) {
  return (
    <motion.div className={className} initial={{ opacity: 0, y: 24 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-40px" }} transition={{ duration: 0.7, delay, ease: [0.23, 1, 0.32, 1] }}>
      {children}
    </motion.div>
  );
}

/** Words appearing one after another. */
export function Words({ text, delay = 0, className }: { text: string; delay?: number; className?: string }) {
  return (
    <span className={className}>
      <span className="sr-only">{text}</span>
      {text.split(" ").map((word, i) => (
        <motion.span key={i} aria-hidden className="inline-block whitespace-pre" initial={{ opacity: 0, y: 12, filter: "blur(6px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} transition={{ duration: 0.8, delay: delay + i * 0.11 }}>
          {word + " "}
        </motion.span>
      ))}
    </span>
  );
}

export function PageHead({ eyebrow, title, sub, side }: { eyebrow: string; title: string; sub: string; side?: boolean }) {
  return (
    // `side`: left-aligned where the heading has a column of its own.
    <Reveal className={side ? "text-center lg:text-left" : "text-center"}>
      <p className="eyebrow">{eyebrow}</p>
      <h2 className="mt-1 text-3xl sm:text-4xl">{title}</h2>
      <p className={`mx-auto mt-1 max-w-xl text-sm text-sepia ${side ? "lg:mx-0" : ""}`}>{sub}</p>
    </Reveal>
  );
}

// Each photo link is signed for five minutes. Reusing it means the browser already has the picture,
// so changing tabs does not blank it and download it again.
const photos = new Map<string, { url: string | null; at: number }>();
const freshPhoto = (id: string) => {
  const hit = photos.get(id);
  return hit && Date.now() - hit.at < 4 * 60_000 ? hit : undefined;
};
/** Call after uploading a new photograph. */
export const forgetPhoto = (id: string) => photos.delete(id);

/** The person's own photograph, or their initial until one is added. */
export function Portrait({ id, name, version = 0, className }: { id: string; name: string; version?: number; className?: string }) {
  const [url, setUrl] = useState<string | null>(() => freshPhoto(id)?.url ?? null);
  useEffect(() => {
    const hit = freshPhoto(id);
    if (hit) return setUrl(hit.url);
    api(`/profiles/${id}/photo`).then((r) => { photos.set(id, { url: r.photo_url, at: Date.now() }); setUrl(r.photo_url); }).catch(() => {});
  }, [id, version]);
  return (
    <span className={cn("portrait relative block size-24 shrink-0 overflow-hidden bg-linear-to-br from-[#fbe3da] to-[#f8a68e]", className)}>
      {url ? (
        // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
        <img src={url} alt={`Photograph of ${name}`} className="size-full object-cover transition duration-700 group-hover:scale-108" />
      ) : (
        <span aria-hidden className="absolute inset-0 grid place-items-center font-serif text-[2.6em] text-ivory">{[...name][0]}</span>
      )}
    </span>
  );
}

export function Modal({ open, onClose, label, children }: { open: boolean; onClose: () => void; label: string; children: React.ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", key);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);
  return (
    <AnimatePresence>
      {open && (
        <motion.div role="dialog" aria-modal="true" aria-label={label} className="fixed inset-0 z-50 overflow-y-auto bg-night/95 backdrop-blur-md" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.4 }}>
          <div className="min-h-full px-4 py-6">
            <button className="btn-ghost fixed right-4 top-4 z-10 bg-white" onClick={onClose} aria-label="Close">
              <X size={16} /> Close
            </button>
            <motion.div className="mx-auto max-w-2xl pt-14" initial={{ y: 30, scale: 0.98 }} animate={{ y: 0, scale: 1 }} transition={{ duration: 0.5, ease: [0.23, 1, 0.32, 1] }}>
              {children}
            </motion.div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function ConfirmDialog({
  open,
  title,
  message: body,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  danger = false,
  busy = false,
  requireText,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  message: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  busy?: boolean;
  requireText?: string;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const [typed, setTyped] = useState("");
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (!open) {
      setTyped("");
      return;
    }
    const prevOverflow = document.body.style.overflow;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      // Restore previous overflow so closing on top of a Modal keeps the page scroll locked.
      document.body.style.overflow = prevOverflow;
    };
  }, [open, busy, onClose]);

  const canConfirm = !busy && (!requireText || typed === requireText);

  if (!mounted) return null;

  // Portal onto document.body so parent transforms/filters (like Modal) never offset fixed centering.
  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="confirm-dialog-title"
          aria-describedby="confirm-dialog-desc"
          className="fixed inset-0 z-[60] grid place-items-center bg-black/35 p-4 backdrop-blur-sm"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.18 }}
          onClick={() => !busy && onClose()}
        >
          <motion.div
            className="w-full max-w-md space-y-4 rounded-3xl bg-white p-6 shadow-2xl ring-1 ring-black/10"
            initial={{ opacity: 0, scale: 0.96, y: 8 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 8 }}
            transition={{ duration: 0.2, ease: [0.23, 1, 0.32, 1] }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3">
              <h3 id="confirm-dialog-title" className="font-serif text-2xl leading-tight text-ivory">
                {title}
              </h3>
              <button
                type="button"
                aria-label="Close dialog"
                disabled={busy}
                onClick={onClose}
                className="btn-ghost !size-8 shrink-0 !p-0"
              >
                <X size={16} />
              </button>
            </div>
            <p id="confirm-dialog-desc" className="text-sm leading-relaxed text-sepia">
              {body}
            </p>
            {requireText && (
              <label className="block space-y-1.5 text-xs text-sepia">
                <span>
                  Type <strong className="font-semibold text-ivory">{requireText}</strong> to confirm
                </span>
                <input
                  className="field text-ivory"
                  autoFocus
                  value={typed}
                  disabled={busy}
                  placeholder={requireText}
                  onChange={(e) => setTyped(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && canConfirm) onConfirm();
                  }}
                />
              </label>
            )}
            <div className="flex flex-wrap justify-end gap-2 pt-1">
              <button type="button" className="btn-ghost" disabled={busy} onClick={onClose}>
                {cancelLabel}
              </button>
              <button
                type="button"
                disabled={!canConfirm}
                onClick={onConfirm}
                className={
                  danger
                    ? "cursor-pointer rounded-full bg-red-600 px-5 py-2 text-sm font-medium text-white transition hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-40"
                    : "btn"
                }
              >
                {busy ? "Working…" : confirmLabel}
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}

/** Header plus sign-in guard for every private page. */
export function Shell({ children, fit }: { children: React.ReactNode; fit?: boolean }) {
  const router = useRouter();
  const [email, setEmail] = useState<string | null>(null);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      if (data.session) setEmail(data.session.user.email ?? "");
      else router.replace("/login");
    });
  }, [router]);

  return (
    <div className="min-h-svh overflow-x-clip">
      <div className={fit ? "mx-auto flex min-h-svh max-w-5xl flex-col px-4 pb-5" : "relative z-10 mx-auto max-w-5xl px-4 pb-6"}>
        <header className="relative z-10 flex items-center justify-between gap-3 py-3">
          <Link href="/family" className="font-serif text-xl tracking-wide text-gold">The Last Human</Link>
          <div className="flex items-center gap-3">
            <span className="hidden text-xs text-sepia sm:inline">{email}</span>
            <button className="btn-ghost" onClick={async () => { sessionStorage.clear(); await supabase.auth.signOut(); router.replace("/"); }}>
              <LogOut size={14} /> Sign out
            </button>
          </div>
        </header>
        {email === null ? <Skeleton /> : children}
      </div>
    </div>
  );
}
