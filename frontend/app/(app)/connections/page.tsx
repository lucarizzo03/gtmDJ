"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { api } from "@/lib/client";
import { relativeTime } from "@/lib/format";
import type { Connection, Provider } from "@/lib/types";

const PROVIDERS: { id: Provider; name: string; blurb: string }[] = [
  {
    id: "instagram",
    name: "Instagram DMs",
    blurb: "Needs an Instagram Professional (Business or Creator) account. Booking DMs land here automatically.",
  },
  {
    id: "gmail",
    name: "Gmail",
    blurb: "Reads your inbox for booking emails. Sends only when you click Send.",
  },
];

export default function ConnectionsPage() {
  return (
    <Suspense>
      <Connections />
    </Suspense>
  );
}

function initialNotice(params: URLSearchParams): string | null {
  if (params.get("connected")) return `Connected ${params.get("connected")}. Pulling your messages now…`;
  if (params.get("error")) return `Couldn't connect ${params.get("error")}. Please try again.`;
  return null;
}

function Connections() {
  const params = useSearchParams();
  const [conns, setConns] = useState<Connection[]>([]);
  const [notice, setNotice] = useState<string | null>(() => initialNotice(params));
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => api.listConnections().then(setConns).catch((e) => setNotice(e.message)), []);

  useEffect(() => {
    load();
  }, [load]);

  async function connect(provider: Provider) {
    setBusy(provider);
    try {
      const { url } = await api.startConnection(provider);
      window.location.assign(url);
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Could not start connection");
      setBusy(null);
    }
  }

  async function sync(c: Connection) {
    setBusy(c.id);
    try {
      const r = await api.syncNow(c.id);
      setNotice(`Synced ${c.handle}: ${r.threads_processed} conversations checked, ${r.drafts_created} new drafts.`);
      await load();
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "Sync failed");
    } finally {
      setBusy(null);
    }
  }

  async function disconnect(c: Connection) {
    if (!confirm(`Disconnect ${c.handle}?`)) return;
    await api.disconnect(c.id);
    await load();
  }

  return (
    <div className="max-w-3xl">
      <h1 className="text-2xl font-semibold">Connections</h1>
      <p className="mb-6 mt-1 text-sm text-zinc-400">
        Connect the places where bookers reach you. Your agent reads messages and drafts replies,
        but never sends anything on its own.
      </p>
      {notice && <div className="card mb-6 p-3 text-sm text-zinc-300">{notice}</div>}
      <div className="space-y-4">
        {PROVIDERS.map((p) => {
          const accounts = conns.filter((c) => c.provider === p.id);
          return (
            <div key={p.id} className="card p-5">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <h2 className="font-medium">{p.name}</h2>
                  <p className="mt-1 text-sm text-zinc-400">{p.blurb}</p>
                </div>
                <button className="btn btn-primary shrink-0" disabled={busy === p.id} onClick={() => connect(p.id)}>
                  {accounts.length ? "Add another" : "Connect"}
                </button>
              </div>
              {accounts.map((c) => (
                <div key={c.id} className="mt-4 flex items-center gap-3 rounded-lg bg-black/30 px-3 py-2 text-sm">
                  <span className={`h-2 w-2 rounded-full ${c.status === "active" ? "bg-accent" : "bg-red-400"}`} />
                  <span className="font-medium">{p.id === "instagram" ? `@${c.handle}` : c.handle}</span>
                  <span className="text-zinc-500">
                    {c.status === "error"
                      ? c.last_error ?? "Needs reconnecting"
                      : c.last_synced_at
                        ? `synced ${relativeTime(c.last_synced_at)}`
                        : "waiting for first sync"}
                  </span>
                  <div className="ml-auto flex gap-2">
                    {c.status === "error" ? (
                      <button className="btn btn-ghost text-xs" onClick={() => connect(c.provider)}>Reconnect</button>
                    ) : (
                      <button className="btn btn-ghost text-xs" disabled={busy === c.id} onClick={() => sync(c)}>
                        {busy === c.id ? "Syncing…" : "Sync now"}
                      </button>
                    )}
                    <button className="btn btn-danger text-xs" onClick={() => disconnect(c)}>Disconnect</button>
                  </div>
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
