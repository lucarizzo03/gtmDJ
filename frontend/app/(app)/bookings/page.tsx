"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/client";
import { money, shortDate } from "@/lib/format";
import type { Booking } from "@/lib/types";

const today = () => new Date().toISOString().slice(0, 10);

export default function BookingsPage() {
  const [bookings, setBookings] = useState<Booking[]>([]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => api.listBookings().then(setBookings).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  const upcoming = bookings.filter((b) => b.event_date >= today() && b.status !== "cancelled");
  const past = bookings.filter((b) => b.event_date < today() || b.status === "cancelled").reverse();

  async function patch(b: Booking, p: Partial<Booking>) {
    await api.updateBooking(b.id, p);
    load();
  }

  return (
    <div className="max-w-4xl">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Bookings</h1>
          <p className="mt-1 text-sm text-zinc-400">Every gig you&apos;ve locked in, plus the ones you&apos;ve played.</p>
        </div>
        <button className="btn btn-primary" onClick={() => setAdding(true)}>Add a gig</button>
      </div>
      {error && <p className="mt-4 text-sm text-red-300">{error}</p>}
      {adding && <AddBooking onDone={() => { setAdding(false); load(); }} />}

      <h2 className="mb-3 mt-8 text-sm font-medium uppercase tracking-wide text-zinc-400">Upcoming</h2>
      <BookingTable rows={upcoming} empty="No upcoming gigs yet. They'll show up here once you confirm a booking."
        actions={(b) => (
          <>
            <select className="input w-auto py-1 text-xs" value={b.deposit_status}
              onChange={(e) => patch(b, { deposit_status: e.target.value as Booking["deposit_status"] })}>
              <option value="none">No deposit</option>
              <option value="pending">Deposit pending</option>
              <option value="paid">Deposit paid</option>
            </select>
            <button className="btn btn-danger text-xs" onClick={() => patch(b, { status: "cancelled" })}>Cancel</button>
          </>
        )} />

      <h2 className="mb-3 mt-8 text-sm font-medium uppercase tracking-wide text-zinc-400">Past</h2>
      <BookingTable rows={past} empty="Nothing here yet."
        actions={(b) => b.status === "confirmed" ? (
          <button className="btn btn-ghost text-xs" onClick={() => patch(b, { status: "played" })}>Mark played</button>
        ) : <span className="text-xs capitalize text-zinc-500">{b.status}</span>} />
    </div>
  );
}

function BookingTable({ rows, empty, actions }: {
  rows: Booking[]; empty: string; actions: (b: Booking) => React.ReactNode;
}) {
  if (rows.length === 0) return <p className="card p-4 text-sm text-zinc-500">{empty}</p>;
  return (
    <div className="card divide-y divide-white/5">
      {rows.map((b) => (
        <div key={b.id} className="flex items-center gap-4 p-4 text-sm">
          <div className="w-28 font-medium">{shortDate(b.event_date)}</div>
          <div className="flex-1">
            <div>{b.venue || "Venue tbd"}</div>
            <div className="text-xs text-zinc-500">{b.city}</div>
          </div>
          <div className="w-24 text-right">{money(b.fee, b.currency)}</div>
          <div className="flex w-64 justify-end gap-2">{actions(b)}</div>
        </div>
      ))}
    </div>
  );
}

function AddBooking({ onDone }: { onDone: () => void }) {
  const [v, setV] = useState({ event_date: "", venue: "", city: "", fee: "", currency: "USD", notes: "" });
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api.createBooking({
        event_date: v.event_date, venue: v.venue, city: v.city,
        fee: v.fee === "" ? null : Number(v.fee), currency: v.currency, notes: v.notes,
        deposit_status: "none", status: "confirmed",
      });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    }
  }
  return (
    <form onSubmit={submit} className="card mt-6 grid grid-cols-6 items-end gap-3 p-4">
      <label className="col-span-2"><span className="label">Date</span>
        <input type="date" required className="input" value={v.event_date} onChange={(e) => setV({ ...v, event_date: e.target.value })} /></label>
      <label className="col-span-2"><span className="label">Venue</span>
        <input className="input" value={v.venue} onChange={(e) => setV({ ...v, venue: e.target.value })} /></label>
      <label className="col-span-2"><span className="label">City</span>
        <input className="input" value={v.city} onChange={(e) => setV({ ...v, city: e.target.value })} /></label>
      <label className="col-span-2"><span className="label">Fee</span>
        <input type="number" min={0} className="input" value={v.fee} onChange={(e) => setV({ ...v, fee: e.target.value })} /></label>
      <label><span className="label">Currency</span>
        <input className="input" maxLength={3} value={v.currency} onChange={(e) => setV({ ...v, currency: e.target.value.toUpperCase() })} /></label>
      <div className="col-span-3 flex justify-end gap-2">
        {error && <span className="mr-auto text-sm text-red-300">{error}</span>}
        <button type="button" className="btn btn-ghost" onClick={onDone}>Cancel</button>
        <button className="btn btn-primary">Save gig</button>
      </div>
    </form>
  );
}
