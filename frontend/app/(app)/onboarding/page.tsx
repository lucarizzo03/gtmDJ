"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/client";
import type { Profile } from "@/lib/types";

const EMPTY: Profile = {
  artist_name: "", genres: [], home_city: "", min_fee: null, currency: "USD", travel_terms: "",
  epk_url: "", links: [], availability_notes: "", tone: "", email_signature: "",
};

export default function ProfilePage() {
  const [p, setP] = useState<Profile>(EMPTY);
  const [genres, setGenres] = useState("");
  const [links, setLinks] = useState("");
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api.getProfile().then((data) => {
      setP(data);
      setGenres(data.genres.join(", "));
      setLinks(data.links.join("\n"));
    }).catch((e) => setStatus(e.message));
  }, []);

  const set = <K extends keyof Profile>(k: K, v: Profile[K]) => setP((prev) => ({ ...prev, [k]: v }));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setStatus("Saving…");
    try {
      await api.saveProfile({
        ...p,
        genres: genres.split(",").map((g) => g.trim()).filter(Boolean),
        links: links.split("\n").map((l) => l.trim()).filter(Boolean),
      });
      setStatus("Saved. Your agent will use this when drafting replies.");
    } catch (err) {
      setStatus(err instanceof Error ? err.message : "Could not save");
    }
  }

  return (
    <div className="max-w-2xl">
      <h1 className="text-2xl font-semibold">Artist profile</h1>
      <p className="mb-6 mt-1 text-sm text-zinc-400">
        Your agent writes drafts using these details. It won&apos;t offer less than your minimum fee.
      </p>
      <form onSubmit={save} className="card grid grid-cols-2 gap-4 p-6">
        <Field label="Artist name">
          <input className="input" value={p.artist_name} onChange={(e) => set("artist_name", e.target.value)} />
        </Field>
        <Field label="Home city">
          <input className="input" value={p.home_city} onChange={(e) => set("home_city", e.target.value)} />
        </Field>
        <Field label="Genres (comma separated)" wide>
          <input className="input" value={genres} placeholder="melodic techno, house"
            onChange={(e) => setGenres(e.target.value)} />
        </Field>
        <Field label="Minimum fee">
          <input className="input" type="number" min={0} value={p.min_fee ?? ""}
            onChange={(e) => set("min_fee", e.target.value === "" ? null : Number(e.target.value))} />
        </Field>
        <Field label="Currency">
          <input className="input" value={p.currency} maxLength={3}
            onChange={(e) => set("currency", e.target.value.toUpperCase())} />
        </Field>
        <Field label="Travel & hospitality terms" wide>
          <textarea className="input min-h-20" value={p.travel_terms}
            placeholder="Flights + 1 night hotel for gigs over 3h away"
            onChange={(e) => set("travel_terms", e.target.value)} />
        </Field>
        <Field label="Press kit / EPK link" wide>
          <input className="input" type="url" value={p.epk_url} onChange={(e) => set("epk_url", e.target.value)} />
        </Field>
        <Field label="Links (one per line: SoundCloud, mixes, RA…)" wide>
          <textarea className="input min-h-20" value={links} onChange={(e) => setLinks(e.target.value)} />
        </Field>
        <Field label="Availability notes" wide>
          <textarea className="input min-h-16" value={p.availability_notes}
            placeholder="Touring EU in March; Fridays usually open"
            onChange={(e) => set("availability_notes", e.target.value)} />
        </Field>
        <Field label="Tone of voice" wide>
          <input className="input" value={p.tone} placeholder="warm, confident, short"
            onChange={(e) => set("tone", e.target.value)} />
        </Field>
        <Field label="Email signature" wide>
          <textarea className="input min-h-16" value={p.email_signature}
            onChange={(e) => set("email_signature", e.target.value)} />
        </Field>
        <div className="col-span-2 flex items-center gap-3">
          <button className="btn btn-primary">Save profile</button>
          {status && <span className="text-sm text-zinc-400">{status}</span>}
        </div>
      </form>
    </div>
  );
}

function Field({ label, wide, children }: { label: string; wide?: boolean; children: React.ReactNode }) {
  return (
    <label className={wide ? "col-span-2" : ""}>
      <span className="label">{label}</span>
      {children}
    </label>
  );
}
