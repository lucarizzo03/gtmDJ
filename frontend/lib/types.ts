// Mirrors backend/app/api_schemas.py

export type Provider = "gmail" | "instagram";
export type Stage =
  | "new"
  | "qualifying"
  | "negotiating"
  | "booked"
  | "completed"
  | "lost"
  | "not_a_lead";
export type DraftStatus = "pending" | "edited" | "sending" | "sent" | "discarded" | "superseded";

export interface Profile {
  user_id?: string;
  artist_name: string;
  genres: string[];
  home_city: string;
  min_fee: number | null;
  currency: string;
  travel_terms: string;
  epk_url: string;
  links: string[];
  availability_notes: string;
  tone: string;
  email_signature: string;
}

export interface Connection {
  id: string;
  provider: Provider;
  handle: string;
  status: "active" | "error" | "disconnected";
  last_error: string | null;
  last_synced_at: string | null;
  created_at: string;
}

export interface Contact {
  id: string;
  handle: string;
  display_name: string;
  org: string;
  contact_type: string;
}

export interface Message {
  id: string;
  direction: "in" | "out";
  sender: string;
  sender_name: string;
  body: string;
  sent_at: string;
}

export interface Lead {
  id: string;
  thread_id: string;
  source: Provider;
  category: string;
  stage: Stage;
  suggested_stage: Stage | null;
  confidence: number;
  summary: string;
  event_date: string | null;
  venue: string | null;
  city: string | null;
  fee_offered: number | null;
  currency: string | null;
  set_length_minutes: number | null;
  open_questions: string[];
  notes: string;
  next_follow_up_at: string | null;
  created_at: string;
  updated_at: string;
  contact: Contact | null;
}

export interface Draft {
  id: string;
  thread_id: string;
  lead_id: string | null;
  kind: "reply" | "follow_up";
  subject: string | null;
  body: string;
  status: DraftStatus;
  created_by: string;
  sent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SendWindow {
  can_send: boolean;
  window: "always" | "standard" | "human_agent" | "closed";
  closes_at: string | null;
}

export interface ThreadSummary {
  id: string;
  provider: Provider;
  subject: string;
  contact: Contact | null;
  last_message_at: string | null;
  last_message_preview: string;
  last_direction: "in" | "out" | null;
  lead: Lead | null;
  pending_draft_id: string | null;
}

export interface ThreadDetail extends ThreadSummary {
  messages: Message[];
  drafts: Draft[];
  send_window: SendWindow;
}

export interface Booking {
  id: string;
  lead_id: string | null;
  event_date: string;
  venue: string;
  city: string;
  fee: number | null;
  currency: string;
  deposit_status: "none" | "pending" | "paid";
  status: "confirmed" | "played" | "cancelled";
  notes: string;
  created_at: string;
}

export interface Stats {
  total_leads: number;
  active_leads: number;
  awaiting_reply: number;
  leads_by_stage: Partial<Record<Stage, number>>;
  leads_by_source: Partial<Record<Provider, number>>;
  leads_per_week: ({ week: string } & Partial<Record<Provider, number>>)[];
  median_response_hours: number | null;
  reply_rate: number | null;
  conversion_rate: number | null;
  decided_leads: number;
  bookings_total: number;
  bookings_per_month: { month: string; count: number }[];
  gigs_played: number;
  upcoming_gigs: number;
  next_gig: { date: string; venue: string; city: string } | null;
  fee_total_by_currency: Record<string, number>;
  average_fee: number | null;
  cities_played: string[];
  venues_played: string[];
  drafts_sent: number;
  drafts_edited_before_send: number;
}
