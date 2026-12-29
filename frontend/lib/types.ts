/** A permission nobody has answered yet is also listed, as not granted and with no `revoked_at`. */
export type Consent = { consent_type: string; granted: boolean; revoked_at?: string | null };

export type Role = "owner" | "editor" | "viewer";

export type Profile = {
  /** What the signed-in person may do with this archive. */
  role?: Role;
  profile_id: string;
  display_name: string;
  preferred_language: string;
  description?: string | null;
  memory_count: number;
  recording_count: number;
  last_recorded_at?: string | null;
  consents?: Consent[];
  created_at: string;
};

export type Recording = {
  recording_id: string;
  profile_id: string;
  title: string | null;
  recording_type: string;
  status: string;
  duration_seconds?: number | null;
  created_at: string;
};

export type MemorySummary = {
  memory_id: string;
  profile_id: string;
  title: string;
  summary: string;
  category: string | null;
  language: string;
  verification_status: "needs_review" | "verified" | "rejected";
  source_recording_id: string;
  created_at: string;
};

export type Entity = { entity_id: string; name: string };

export type DocumentItem = {
  document_id: string;
  title: string;
  author: "them" | "about" | "record";
  status: string;
  partial: boolean;
  hidden_numbers: number;
  memory_count: number;
};

export type MemoryDetail = MemorySummary & {
  source_document?: { recording_id: string; title: string; author: DocumentItem["author"] } | null;
  original_text: string | null;
  people: Entity[];
  places: Entity[];
  uncertainties?: string[];
};

export type LifeEvent = {
  event_id: string;
  memory_id: string;
  title: string;
  description: string | null;
  time_period: string | null;
  start_year: number | null;
  end_year: number | null;
  date_certainty: string;
  category: string | null;
  verification_status: string;
  people: Entity[];
  places: Entity[];
};

export type Voice = {
  voice_profile_id: string;
  display_name: string;
  status: string;
  error_message?: string | null;
  test_audio_url?: string | null;
};

export type Source = {
  memory_id: string;
  recording_id: string | null;
  excerpt: string;
  start_seconds: number | null;
  end_seconds: number | null;
};

/** One question and its answer in a conversation. */
export type Turn = {
  id: string;
  question: string;
  answer: string;
  status: string;
  sources: Source[];
  audioUrl: string | null;
  /** A reply still to be spoken, streamed while it is generated. */
  speechId?: string | null;
};

export type InterviewCategory = {
  id: string;
  name: string;
  description: string;
  starter_question_hi: string;
  starter_question_en: string;
  starter_question?: string;
};
