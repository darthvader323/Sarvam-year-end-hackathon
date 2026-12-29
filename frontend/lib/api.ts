import { createClient } from "@supabase/supabase-js";

// A reset link lands on the home page if /reset is not allowed in Supabase's
// redirect list. Send it on to the right page before the client reads it.
if (typeof window !== "undefined" && window.location.hash.includes("type=recovery") && window.location.pathname !== "/reset") {
  window.location.replace("/reset" + window.location.hash);
}

export const supabase = createClient(
  process.env.NEXT_PUBLIC_SUPABASE_URL!,
  process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!,
);

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export const LANGUAGES = [
  ["hi-IN", "हिन्दी (Hindi)"],
  ["en-IN", "English"],
  ["bn-IN", "বাংলা (Bengali)"],
  ["ta-IN", "தமிழ் (Tamil)"],
  ["te-IN", "తెలుగు (Telugu)"],
  ["mr-IN", "मराठी (Marathi)"],
  ["gu-IN", "ગુજરાતી (Gujarati)"],
  ["kn-IN", "ಕನ್ನಡ (Kannada)"],
  ["ml-IN", "മലയാളം (Malayalam)"],
  ["pa-IN", "ਪੰਜਾਬੀ (Punjabi)"],
] as const;

// The last answer to each read, so a screen opened again can show it at once while it is fetched afresh.
const seen = new Map<string, unknown>();
export const peek = <T>(path: string) => seen.get(path) as T | undefined;
if (typeof window !== "undefined") supabase.auth.onAuthStateChange((event) => event === "SIGNED_OUT" && seen.clear());

export async function api<T = any>(path: string, method = "GET", body?: unknown): Promise<T> {
  const { data } = await supabase.auth.getSession();
  let res: Response;
  try {
    res = await fetch(API + path, {
      method,
      headers: {
        Authorization: `Bearer ${data.session?.access_token ?? ""}`,
        // Audio and images go as they are; everything else is JSON.
        ...(body === undefined ? {} : { "Content-Type": body instanceof Blob ? body.type : "application/json" }),
      },
      body: body === undefined ? undefined : body instanceof Blob ? body : JSON.stringify(body),
    });
  } catch {
    throw new Error("Cannot reach the server. Is the backend running on port 8000?");
  }
  if (res.status === 204) return undefined as T;
  const json = await res.json().catch(() => null);
  if (!res.ok) throw new Error(json?.error?.message ?? `Request failed (${res.status})`);
  if (method === "GET") seen.set(path, json.data);
  return json.data as T;
}

/** A spoken reply, read as it is generated (16-bit mono PCM at 24 kHz). */
export async function apiStream(path: string): Promise<Response> {
  const { data } = await supabase.auth.getSession();
  const res = await fetch(API + path, { headers: { Authorization: `Bearer ${data.session?.access_token ?? ""}` } });
  if (!res.ok || !res.body) throw new Error((await res.json().catch(() => null))?.error?.message ?? "The reply could not be spoken.");
  return res;
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** Poll a background job until it finishes; throws with the job's message if it fails. */
export async function waitForJob(jobId: string) {
  for (let i = 0; i < 150; i++) {
    const job = await api(`/jobs/${jobId}`);
    if (job.status === "completed") return job.result;
    if (job.status === "failed" || job.status === "cancelled") {
      throw new Error(job.error?.message ?? job.error_message ?? `The task ${job.status}.`);
    }
    await sleep(2000);
  }
  throw new Error("This is taking longer than expected. Check back in a few minutes.");
}

/** Convert any recording the browser can play into mono 16-bit WAV. */
export async function toWav(blob: Blob, maxSeconds = Infinity): Promise<{ wav: Blob; seconds: number }> {
  const context = new AudioContext();
  const decoded = await context.decodeAudioData(await blob.arrayBuffer());
  await context.close();
  const rate = 24000;
  const seconds = Math.min(decoded.duration, maxSeconds);
  const offline = new OfflineAudioContext(1, Math.ceil(seconds * rate), rate);
  const source = offline.createBufferSource();
  source.buffer = decoded;
  source.connect(offline.destination);
  source.start();
  const samples = (await offline.startRendering()).getChannelData(0);

  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at: number, value: string) =>
    [...value].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  text(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, "data");
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((s, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, s)) * 0x7fff, true));
  return { wav: new Blob([view], { type: "audio/wav" }), seconds };
}

/** Create a recording, upload the audio straight to private storage and confirm it. */
export async function uploadRecording(
  audio: Blob,
  details: Record<string, unknown>,
  mimeType?: string,
): Promise<string> {
  const contentType = mimeType || audio.type || "audio/wav";
  const rec = await api("/recordings", "POST", { ...details, mime_type: contentType });
  const upload = await api(`/recordings/${rec.recording_id}/upload-url`, "POST", {
    mime_type: contentType,
    file_size_bytes: audio.size,
  });
  const put = await fetch(upload.upload_url, {
    method: "PUT",
    headers: { "Content-Type": contentType },
    body: audio,
  });
  if (!put.ok) throw new Error("The audio could not be uploaded. Please try again.");
  await api(`/recordings/${rec.recording_id}/complete-upload`, "POST", {
    storage_path: upload.storage_path,
    file_size_bytes: audio.size,
  });
  return rec.recording_id;
}

export async function narrate(body: Record<string, unknown>): Promise<string> {
  const created = await api("/narration", "POST", body);
  if (created.job_id) await waitForJob(created.job_id);
  return (await api(`/narration/${created.narration_id}/audio-url`)).audio_url;
}

export const message = (error: unknown) => (error instanceof Error ? error.message : String(error));

/** Shrink a chosen picture to a modest JPEG before it is stored. */
async function drawScaledToJpeg(source: CanvasImageSource, width: number, height: number): Promise<Blob> {
  if (!width || !height) throw new Error("That photo appears to be empty. Please choose another image.");
  const scale = Math.min(1, 900 / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("This browser could not process the photograph.");
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("That picture could not be read."))),
      "image/jpeg",
      0.85,
    ),
  );
}

function loadImageElement(file: File): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      reject(new Error("IMG_DECODE_FAILED"));
    };
    img.src = url;
  });
}

export async function toPortrait(file: File): Promise<Blob> {
  try {
    const bitmap = await createImageBitmap(file);
    try {
      return await drawScaledToJpeg(bitmap, bitmap.width, bitmap.height);
    } finally {
      bitmap.close();
    }
  } catch {
    // Some Android Chrome builds fail createImageBitmap on gallery JPEGs that <img> still decodes.
    try {
      const img = await loadImageElement(file);
      return await drawScaledToJpeg(img, img.naturalWidth, img.naturalHeight);
    } catch {
      throw new Error(
        "That photo format couldn't be read in this browser. Please try a standard JPG, PNG, or WebP image.",
      );
    }
  }
}

// The script each language is written in; Hindi and Marathi share one.
const SCRIPTS: Record<string, RegExp> = {
  hi: /[\u0900-\u097F]/, mr: /[\u0900-\u097F]/, bn: /[\u0980-\u09FF]/, pa: /[\u0A00-\u0A7F]/, gu: /[\u0A80-\u0AFF]/,
  ta: /[\u0B80-\u0BFF]/, te: /[\u0C00-\u0C7F]/, kn: /[\u0C80-\u0CFF]/, ml: /[\u0D00-\u0D7F]/,
};

// Common Hindi words as people type them in English letters. None of these is an everyday English word.
const ROMAN_HINDI = /\b(aap|aapka|aapke|aapki|aapko|apka|apke|apki|apna|apne|tum|tumhara|tumhare|mera|mere|meri|mujhe|hamara|kya|kyun|kyon|kaisa|kaise|kaisi|kahan|kab|kaun|kitna|hai|hain|hoon|tha|thi|raha|rahi|rahe|karte|karta|karti|nahi|nahin|bahut|accha|acha|achha|thoda|kuch|bachpan|yaad|gaon|shaadi|kaam|naukri|pehli|pehla|batao|bataiye|bataye|sunao|namaste|namaskar|thik|theek|thikk|hona|haal)\b/gi;

/** Two such words, or one in a very short line, make it Hindi rather than English. */
function isRomanHindi(text: string) {
  const found = text.match(ROMAN_HINDI)?.length ?? 0;
  return found >= 2 || (found === 1 && text.trim().split(/\s+/).length <= 3);
}

// Default short sample sentence for testing a cloned voice in each supported language.
const VOICE_TEST_PHRASES: Record<string, string> = {
  "hi-IN": "नमस्ते। यह मेरी आवाज़ का एक परीक्षण है।",
  "en-IN": "Hello. This is a test of my preserved voice.",
  "bn-IN": "নমস্কার। এটি আমার সংরক্ষিত কণ্ঠস্বরের একটি পরীক্ষা।",
  "ta-IN": "வணக்கம். இது எனது பாதுகாக்கப்பட்ட குரலின் சோதனை.",
  "te-IN": "నమస్కారం. ఇది నా భద్రపరిచిన స్వరం యొక్క పరీక్ష.",
  "mr-IN": "नमस्कार. ही माझ्या जतन केलेल्या आवाजाची चाचणी आहे.",
  "gu-IN": "નમસ્તે. આ મારા સાચવેલા અવાજની કસોટી છે.",
  "kn-IN": "ನಮಸ್ಕಾರ. ಇದು ನನ್ನ ಸಂರಕ್ಷಿಸಿದ ಧ್ವನಿಯ ಪರೀಕ್ಷೆ.",
  "ml-IN": "നമസ്കാരം. ഇത് എന്റെ സംരക്ഷിച്ച ശബ്ദത്തിന്റെ ഒരു പരീക്ഷണമാണ്.",
  "pa-IN": "ਸਤ ਸ੍ਰੀ ਅਕਾਲ। ਇਹ ਮੇਰੀ ਸੰਭਾਲੀ ਹੋਈ ਆਵਾਜ਼ ਦੀ ਇੱਕ ਪਰਖ ਹੈ।",
};

/** Pick the cloned-voice test sentence and BCP-47 code for a profile's preferred language. */
export function voiceTestPhrase(preferredLanguage: string): { language: string; text: string } {
  const normalized = (preferredLanguage || "en-IN").trim().toLowerCase();
  const match = LANGUAGES.find(([code]) => code.toLowerCase() === normalized || code.slice(0, 2) === normalized.slice(0, 2))?.[0] ?? "en-IN";
  return { language: match, text: VOICE_TEST_PHRASES[match] ?? VOICE_TEST_PHRASES["en-IN"] };
}

/** The language to answer in. A detected language is ignored when the words are not written in its script. */
export function replyLanguage(text: string, spoken: string | null): string {
  const detected = LANGUAGES.find(([code]) => code === spoken)?.[0];
  if (detected && (detected === "en-IN" || SCRIPTS[detected.slice(0, 2)].test(text))) return detected;
  // Check unique Indic scripts first; Devanagari (hi/mr) falls back to hi-IN when spoken language is absent.
  for (const [prefix, code] of [
    ["bn", "bn-IN"],
    ["pa", "pa-IN"],
    ["gu", "gu-IN"],
    ["ta", "ta-IN"],
    ["te", "te-IN"],
    ["kn", "kn-IN"],
    ["ml", "ml-IN"],
    ["hi", "hi-IN"],
  ] as const) {
    if (SCRIPTS[prefix].test(text)) return code;
  }
  return isRomanHindi(text) ? "hi-IN" : "en-IN";
}
