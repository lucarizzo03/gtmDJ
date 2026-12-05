"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { BookDialog } from "@/components/BookDialog";
import { ProviderBadge } from "@/components/Badges";
import { api } from "@/lib/client";
import { PIPELINE, STAGE_LABEL, money, shortDate } from "@/lib/format";
import type { Lead, Stage } from "@/lib/types";

export default function LeadsPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [booking, setBooking] = useState<Lead | null>(null);
  const [dragOver, setDragOver] = useState<Stage | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => api.listLeads().then(setLeads).catch((e) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);

  async function moveTo(lead: Lead, stage: Stage) {
    if (stage === lead.stage) return;
    if (stage === "booked") return setBooking(lead);
    setLeads((ls) => ls.map((l) => (l.id === lead.id ? { ...l, stage } : l)));
    try {
      await api.updateLead(lead.id, { stage });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not move lead");
    }
    load();
  }

  return (
    <div>
      <h1 className="text-2xl font-semibold">Pipeline</h1>
      <p className="mb-6 mt-1 text-sm text-zinc-400">
        Drag a lead to a new stage. Dropping it on Booked asks you to confirm the gig details.
      </p>
      {error && <p className="mb-4 text-sm text-red-300">{error}</p>}
      <div className="grid grid-cols-5 gap-4">
        {PIPELINE.map((stage) => {
          const col = leads.filter((l) => l.stage === stage);
          return (
            <div key={stage}
              onDragOver={(e) => { e.preventDefault(); setDragOver(stage); }}
              onDragLeave={() => setDragOver(null)}
              onDrop={(e) => {
                setDragOver(null);
                const lead = leads.find((l) => l.id === e.dataTransfer.getData("text/plain"));
                if (lead) moveTo(lead, stage);
              }}
              className={`min-h-[60vh] rounded-xl border p-3 transition ${
                dragOver === stage ? "border-accent/60 bg-accent/5" : "border-white/10 bg-white/[0.02]"}`}>
              <div className="mb-3 flex items-center justify-between text-sm">
                <span className="font-medium">{STAGE_LABEL[stage]}</span>
                <span className="text-zinc-500">{col.length}</span>
              </div>
              <div className="space-y-2">
                {col.map((lead) => (
                  <div key={lead.id} draggable
                    onDragStart={(e) => e.dataTransfer.setData("text/plain", lead.id)}
                    className="card cursor-grab p-3 text-sm active:cursor-grabbing">
                    <div className="flex items-center gap-2">
                      <ProviderBadge provider={lead.source} />
                      <Link href={`/inbox?thread=${lead.thread_id}`} className="truncate font-medium hover:underline">
                        {lead.contact?.org || lead.contact?.display_name || lead.contact?.handle || "Lead"}
                      </Link>
                    </div>
                    <div className="mt-2 text-xs text-zinc-400">
                      {shortDate(lead.event_date)} · {lead.city || lead.venue || "location tbd"}
                    </div>
                    <div className="mt-1 text-xs text-zinc-300">{money(lead.fee_offered, lead.currency)}</div>
                    {lead.suggested_stage && lead.suggested_stage !== lead.stage && (
                      <div className="mt-2 rounded-md bg-accent/10 p-2 text-xs">
                        Agent thinks this is <b>{STAGE_LABEL[lead.suggested_stage]}</b>.
                        <div className="mt-1 flex gap-2">
                          <button className="text-accent hover:underline"
                            onClick={() => moveTo(lead, lead.suggested_stage as Stage)}>Confirm</button>
                          <button className="text-zinc-400 hover:underline"
                            onClick={async () => { await api.updateLead(lead.id, { dismiss_suggestion: true }); load(); }}>
                            Dismiss
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
      {booking && (
        <BookDialog
          lead={booking}
          onCancel={() => setBooking(null)}
          onConfirm={async (v) => {
            await api.bookLead(booking.id, v);
            setBooking(null);
            load();
          }}
        />
      )}
    </div>
  );
}
