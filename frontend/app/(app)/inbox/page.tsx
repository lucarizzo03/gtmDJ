"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ProviderBadge, StageBadge } from "@/components/Badges";
import { DraftEditor } from "@/components/DraftEditor";
import { api } from "@/lib/client";
import { money, relativeTime, shortDate } from "@/lib/format";
import type { ThreadDetail, ThreadSummary } from "@/lib/types";

const VIEWS = [
  { id: "needs_reply", label: "Needs reply" },
  { id: "leads", label: "All leads" },
  { id: "other", label: "Other" },
] as const;

export default function InboxPage() {
  return (
    <Suspense>
      <Inbox />
    </Suspense>
  );
}

function Inbox() {
  const linkedThread = useSearchParams().get("thread");
  const [view, setView] = useState<(typeof VIEWS)[number]["id"]>(linkedThread ? "leads" : "needs_reply");
  const [threads, setThreads] = useState<ThreadSummary[]>([]);
  const [picked, setPicked] = useState<string | null>(linkedThread);
  const [loaded, setLoaded] = useState<ThreadDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0); // bump to reload after an action

  const selected = picked ?? threads[0]?.id ?? null;
  const detail = loaded && loaded.id === selected ? loaded : null;

  useEffect(() => {
    let live = true;
    api.listThreads(view)
      .then((list) => { if (live) setThreads(list); })
      .catch((e) => { if (live) setError(e instanceof Error ? e.message : "Could not load inbox"); });
    return () => { live = false; };
  }, [view, version]);

  useEffect(() => {
    if (!selected) return;
    let live = true;
    api.getThread(selected)
      .then((d) => { if (live) setLoaded(d); })
      .catch((e) => { if (live) setError(e instanceof Error ? e.message : "Could not load thread"); });
    return () => { live = false; };
  }, [selected, version]);

  const refresh = async () => setVersion((v) => v + 1);
  const draft = detail?.drafts[0];

  return (
    <div className="flex h-[calc(100vh-4rem)] gap-6">
      <section className="flex w-80 shrink-0 flex-col">
        <h1 className="mb-3 text-2xl font-semibold">Inbox</h1>
        <div className="mb-3 flex gap-1">
          {VIEWS.map((v) => (
            <button key={v.id}
              className={`btn text-xs ${view === v.id ? "bg-white/10 text-white" : "text-zinc-400 hover:bg-white/5"}`}
              onClick={() => { setView(v.id); setPicked(null); }}>
              {v.label}
            </button>
          ))}
        </div>
        {error && <p className="text-sm text-red-300">{error}</p>}
        <ul className="flex-1 space-y-1 overflow-y-auto pr-1">
          {threads.length === 0 && (
            <li className="p-4 text-sm text-zinc-500">
              {view === "needs_reply" ? "You're all caught up." : "Nothing here yet."}
            </li>
          )}
          {threads.map((t) => (
            <li key={t.id}>
              <button onClick={() => setPicked(t.id)}
                className={`w-full rounded-lg p-3 text-left transition ${selected === t.id ? "bg-white/10" : "hover:bg-white/5"}`}>
                <div className="flex items-center gap-2">
                  <ProviderBadge provider={t.provider} />
                  <span className="truncate text-sm font-medium">
                    {t.contact?.display_name || t.contact?.handle || "Unknown"}
                  </span>
                  <span className="ml-auto shrink-0 text-xs text-zinc-500">{relativeTime(t.last_message_at)}</span>
                </div>
                <p className="mt-1 line-clamp-2 text-xs text-zinc-400">
                  {t.last_direction === "out" && <span className="text-zinc-500">You: </span>}
                  {t.last_message_preview}
                </p>
                <div className="mt-2 flex items-center gap-2">
                  {t.lead && <StageBadge stage={t.lead.stage} />}
                  {t.pending_draft_id && <span className="text-xs text-accent">Draft ready</span>}
                </div>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="min-w-0 flex-1 overflow-y-auto">
        {!detail ? (
          <div className="grid h-full place-items-center text-sm text-zinc-500">Pick a conversation</div>
        ) : (
          <div className="mx-auto max-w-3xl space-y-4 pb-10">
            <header className="flex items-center gap-3">
              <ProviderBadge provider={detail.provider} />
              <div>
                <h2 className="text-lg font-semibold">
                  {detail.contact?.display_name || detail.contact?.handle}
                  {detail.contact?.org && <span className="font-normal text-zinc-400"> · {detail.contact.org}</span>}
                </h2>
                {detail.subject && <p className="text-sm text-zinc-400">{detail.subject}</p>}
              </div>
              {detail.lead && <div className="ml-auto"><StageBadge stage={detail.lead.stage} /></div>}
            </header>

            {detail.lead && detail.lead.stage !== "not_a_lead" && (
              <div className="card grid grid-cols-4 gap-3 p-4 text-sm">
                <Fact label="Date" value={shortDate(detail.lead.event_date)} />
                <Fact label="Venue" value={[detail.lead.venue, detail.lead.city].filter(Boolean).join(", ") || "—"} />
                <Fact label="Fee offered" value={money(detail.lead.fee_offered, detail.lead.currency)} />
                <Fact label="Set" value={detail.lead.set_length_minutes ? `${detail.lead.set_length_minutes} min` : "—"} />
                {detail.lead.open_questions.length > 0 && (
                  <div className="col-span-4 text-xs text-zinc-400">
                    Still need: {detail.lead.open_questions.join(" · ")}
                  </div>
                )}
              </div>
            )}

            <div className="space-y-3">
              {detail.messages.map((m) => (
                <div key={m.id} className={`flex ${m.direction === "out" ? "justify-end" : ""}`}>
                  <div className={`max-w-[80%] rounded-2xl px-4 py-2.5 text-sm ${
                    m.direction === "out" ? "bg-accent/15 text-zinc-100" : "bg-white/[0.06]"}`}>
                    <p className="whitespace-pre-wrap">{m.body}</p>
                    <p className="mt-1 text-[11px] text-zinc-500">{relativeTime(m.sent_at)}</p>
                  </div>
                </div>
              ))}
            </div>

            {draft ? (
              <DraftEditor
                key={`${draft.id}:${draft.updated_at}`}
                draft={draft}
                provider={detail.provider}
                sendWindow={detail.send_window}
                onSend={async (body, subject) => { await api.sendDraft(draft.id, body, subject); await refresh(); }}
                onSave={async (body, subject) => { await api.editDraft(draft.id, { body, subject: subject ?? undefined }); await refresh(); }}
                onDiscard={async () => { await api.discardDraft(draft.id); await refresh(); }}
                onRegenerate={async () => { await api.regenerateDraft(detail.id, draft.kind); await refresh(); }}
              />
            ) : (
              <div className="card flex items-center justify-between p-4 text-sm text-zinc-400">
                No draft for this conversation.
                <button className="btn btn-ghost" onClick={async () => {
                  const kind = detail.messages.at(-1)?.direction === "out" ? "follow_up" : "reply";
                  await api.regenerateDraft(detail.id, kind);
                  await refresh();
                }}>
                  Draft a {detail.messages.at(-1)?.direction === "out" ? "follow-up" : "reply"}
                </button>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="label">{label}</div>
      <div>{value}</div>
    </div>
  );
}
