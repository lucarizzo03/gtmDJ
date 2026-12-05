import type {
  Booking,
  Connection,
  Draft,
  Lead,
  Profile,
  Provider,
  Stats,
  ThreadDetail,
  ThreadSummary,
} from "./types";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type TokenGetter = () => Promise<string | null>;

export function createApi(
  getToken: TokenGetter,
  baseUrl: string,
  fetchImpl: typeof fetch = (...args) => fetch(...args),
) {
  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const token = await getToken();
    if (!token) throw new ApiError(401, "Not signed in");
    const res = await fetchImpl(`${baseUrl}${path}`, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    if (!res.ok) {
      let detail = res.statusText || `Request failed (${res.status})`;
      try {
        const data = await res.json();
        if (typeof data?.detail === "string") detail = data.detail;
      } catch {
        /* non-JSON error body */
      }
      throw new ApiError(res.status, detail);
    }
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  const q = (params: Record<string, string | boolean | undefined>) => {
    const s = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v !== undefined) s.set(k, String(v));
    const str = s.toString();
    return str ? `?${str}` : "";
  };

  return {
    getProfile: () => request<Profile>("GET", "/me/profile"),
    saveProfile: (p: Profile) => request<Profile>("PUT", "/me/profile", p),

    listConnections: () => request<Connection[]>("GET", "/connections"),
    startConnection: (provider: Provider) =>
      request<{ url: string }>("GET", `/connections/${provider}/start`),
    disconnect: (id: string) => request<void>("DELETE", `/connections/${id}`),
    syncNow: (id: string) =>
      request<{ status: string; threads_processed: number; drafts_created: number }>(
        "POST",
        `/connections/${id}/sync`,
      ),

    listThreads: (view: "leads" | "needs_reply" | "all" | "other" = "leads") =>
      request<ThreadSummary[]>("GET", `/threads${q({ view })}`),
    getThread: (id: string) => request<ThreadDetail>("GET", `/threads/${id}`),
    regenerateDraft: (threadId: string, kind: "reply" | "follow_up" = "reply") =>
      request<Draft>("POST", `/threads/${threadId}/drafts${q({ kind })}`),

    listDrafts: () => request<Draft[]>("GET", "/drafts"),
    editDraft: (id: string, edit: { body?: string; subject?: string }) =>
      request<Draft>("PATCH", `/drafts/${id}`, edit),
    discardDraft: (id: string) => request<Draft>("POST", `/drafts/${id}/discard`),
    sendDraft: (id: string, body: string, subject?: string | null) =>
      request<Draft>("POST", `/drafts/${id}/send`, { body, subject: subject || null }),

    listLeads: (stage?: string) => request<Lead[]>("GET", `/leads${q({ stage })}`),
    updateLead: (id: string, patch: Partial<Lead> & { dismiss_suggestion?: boolean }) =>
      request<Lead>("PATCH", `/leads/${id}`, patch),
    bookLead: (
      id: string,
      data: {
        event_date?: string | null;
        venue?: string | null;
        city?: string | null;
        fee?: number | null;
        currency?: string | null;
        notes?: string;
      },
    ) => request<Booking>("POST", `/leads/${id}/book`, data),

    listBookings: (when: "all" | "upcoming" | "past" = "all") =>
      request<Booking[]>("GET", `/bookings${q({ when })}`),
    createBooking: (b: Omit<Booking, "id" | "lead_id" | "created_at">) =>
      request<Booking>("POST", "/bookings", b),
    updateBooking: (id: string, patch: Partial<Booking>) =>
      request<Booking>("PATCH", `/bookings/${id}`, patch),
    deleteBooking: (id: string) => request<void>("DELETE", `/bookings/${id}`),

    getStats: () => request<Stats>("GET", "/stats"),
  };
}

export type Api = ReturnType<typeof createApi>;
