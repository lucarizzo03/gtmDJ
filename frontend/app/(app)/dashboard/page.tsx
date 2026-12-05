"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/client";
import { money, shortDate } from "@/lib/format";
import type { Stats } from "@/lib/types";

const pct = (v: number | null) => (v === null ? "—" : `${Math.round(v * 100)}%`);

export default function DashboardPage() {
  const [s, setS] = useState<Stats | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.getStats().then(setS).catch((e) => setError(e.message)); }, []);

  if (error) return <p className="text-sm text-red-300">{error}</p>;
  if (!s) return <p className="text-sm text-zinc-500">Loading…</p>;

  const fees = Object.entries(s.fee_total_by_currency);
  const maxWeek = Math.max(1, ...s.leads_per_week.map((w) => (w.gmail ?? 0) + (w.instagram ?? 0)));

  return (
    <div className="max-w-5xl space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Dashboard</h1>
          <p className="mt-1 text-sm text-zinc-400">How your bookings are going.</p>
        </div>
        {s.awaiting_reply > 0 && (
          <Link href="/inbox" className="btn btn-primary">
            {s.awaiting_reply} {s.awaiting_reply === 1 ? "lead is" : "leads are"} waiting on you
          </Link>
        )}
      </div>

      <div className="grid grid-cols-4 gap-4">
        <Tile label="Active leads" value={s.active_leads} hint={`${s.total_leads} total`} />
        <Tile label="Upcoming gigs" value={s.upcoming_gigs}
          hint={s.next_gig ? `Next: ${shortDate(s.next_gig.date)} · ${s.next_gig.venue || s.next_gig.city}` : "None booked yet"} />
        <Tile label="Lead → booking" value={pct(s.conversion_rate)} hint={`${s.bookings_total} gigs booked`} />
        <Tile label="Median reply time"
          value={s.median_response_hours === null ? "—" : `${s.median_response_hours}h`}
          hint="Fast replies win gigs" />
        <Tile label="They reply back" value={pct(s.reply_rate)} hint="after you message them" />
        <Tile label="Gigs played" value={s.gigs_played} hint={`${s.cities_played.length} cities`} />
        <Tile label="Booked fees"
          value={fees.length ? fees.map(([c, v]) => money(v, c)).join(" + ") : "—"}
          hint={s.average_fee ? `avg ${money(s.average_fee, fees[0]?.[0])}` : ""} />
        <Tile label="Drafts sent" value={s.drafts_sent} hint={`${s.drafts_edited_before_send} edited before sending`} />
      </div>

      <div className="grid grid-cols-3 gap-4">
        <div className="card col-span-2 p-5">
          <h2 className="mb-4 text-sm font-medium">New leads per week</h2>
          {s.leads_per_week.length === 0 ? (
            <p className="text-sm text-zinc-500">No leads yet. Connect Instagram or Gmail to get started.</p>
          ) : (
            <div className="flex h-40 items-end gap-2">
              {s.leads_per_week.map((w) => {
                const ig = w.instagram ?? 0, gm = w.gmail ?? 0;
                return (
                  <div key={w.week} className="flex flex-1 flex-col items-center gap-1" title={`${w.week}: ${ig} IG, ${gm} email`}>
                    <div className="flex w-full flex-col justify-end" style={{ height: "8rem" }}>
                      <div className="w-full rounded-t bg-pink-400/70" style={{ height: `${(ig / maxWeek) * 100}%` }} />
                      <div className="w-full bg-sky-400/70" style={{ height: `${(gm / maxWeek) * 100}%` }} />
                    </div>
                    <span className="text-[10px] text-zinc-500">{w.week.slice(5)}</span>
                  </div>
                );
              })}
            </div>
          )}
          <div className="mt-3 flex gap-4 text-xs text-zinc-400">
            <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-pink-400/70" />Instagram</span>
            <span><span className="mr-1 inline-block h-2 w-2 rounded-sm bg-sky-400/70" />Email</span>
          </div>
        </div>
        <div className="card p-5">
          <h2 className="mb-4 text-sm font-medium">Pipeline</h2>
          <ul className="space-y-2 text-sm">
            {(["new", "qualifying", "negotiating", "booked", "lost"] as const).map((st) => (
              <li key={st} className="flex justify-between">
                <span className="capitalize text-zinc-400">{st}</span>
                <span>{s.leads_by_stage[st] ?? 0}</span>
              </li>
            ))}
          </ul>
          {s.venues_played.length > 0 && (
            <>
              <h3 className="mb-2 mt-6 text-sm font-medium">Venues played</h3>
              <p className="text-xs text-zinc-400">{s.venues_played.join(" · ")}</p>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function Tile({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="card p-4">
      <div className="label">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {hint && <div className="mt-1 truncate text-xs text-zinc-500">{hint}</div>}
    </div>
  );
}
