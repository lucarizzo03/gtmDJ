"use client";

import { useState } from "react";
import type { Lead } from "@/lib/types";

export interface BookValues {
  event_date: string;
  venue: string;
  city: string;
  fee: number | null;
  currency: string;
  notes: string;
}

export function BookDialog({ lead, onConfirm, onCancel }: {
  lead: Lead;
  onConfirm: (v: BookValues) => Promise<void>;
  onCancel: () => void;
}) {
  const [v, setV] = useState<BookValues>({
    event_date: lead.event_date ?? "",
    venue: lead.venue ?? "",
    city: lead.city ?? "",
    fee: lead.fee_offered,
    currency: lead.currency ?? "USD",
    notes: "",
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onConfirm(v);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save booking");
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-4" role="dialog" aria-modal>
      <form onSubmit={submit} className="card w-full max-w-md space-y-3 bg-zinc-950 p-6">
        <h2 className="text-lg font-semibold">Confirm booking</h2>
        <p className="text-sm text-zinc-400">Check the details. This adds the gig to your bookings.</p>
        <label className="block"><span className="label">Date</span>
          <input type="date" required className="input" value={v.event_date}
            onChange={(e) => setV({ ...v, event_date: e.target.value })} /></label>
        <div className="grid grid-cols-2 gap-3">
          <label><span className="label">Venue</span>
            <input className="input" value={v.venue} onChange={(e) => setV({ ...v, venue: e.target.value })} /></label>
          <label><span className="label">City</span>
            <input className="input" value={v.city} onChange={(e) => setV({ ...v, city: e.target.value })} /></label>
          <label><span className="label">Fee</span>
            <input type="number" min={0} className="input" value={v.fee ?? ""}
              onChange={(e) => setV({ ...v, fee: e.target.value === "" ? null : Number(e.target.value) })} /></label>
          <label><span className="label">Currency</span>
            <input className="input" maxLength={3} value={v.currency}
              onChange={(e) => setV({ ...v, currency: e.target.value.toUpperCase() })} /></label>
        </div>
        <label className="block"><span className="label">Notes</span>
          <textarea className="input min-h-16" value={v.notes} onChange={(e) => setV({ ...v, notes: e.target.value })} /></label>
        {error && <p className="text-sm text-red-300">{error}</p>}
        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn btn-ghost" onClick={onCancel}>Cancel</button>
          <button className="btn btn-primary" disabled={busy}>Mark as booked</button>
        </div>
      </form>
    </div>
  );
}
