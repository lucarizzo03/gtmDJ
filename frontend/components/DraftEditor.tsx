"use client";

import { useState } from "react";
import { hoursLeft } from "@/lib/format";
import type { Draft, Provider, SendWindow } from "@/lib/types";

export interface DraftEditorProps {
  draft: Draft;
  provider: Provider;
  sendWindow: SendWindow;
  onSend: (body: string, subject: string | null) => Promise<void>;
  onSave: (body: string, subject: string | null) => Promise<void>;
  onDiscard: () => Promise<void>;
  onRegenerate: () => Promise<void>;
}

function windowNote(w: SendWindow): string | null {
  if (w.window === "standard") return "Instagram reply window open.";
  if (w.window === "human_agent") {
    const h = hoursLeft(w.closes_at);
    return `Outside Instagram's 24h window. You can still reply for about ${h ?? "?"}h.`;
  }
  if (w.window === "closed") {
    return "Instagram's reply window has closed. Copy this draft and reply in the Instagram app.";
  }
  return null;
}

/** Remount with `key={draft.id + draft.updated_at}` to reset local edits to a new draft. */
export function DraftEditor(props: DraftEditorProps) {
  const { draft, provider, sendWindow } = props;
  const [body, setBody] = useState(draft.body);
  const [subject, setSubject] = useState(draft.subject ?? "");
  const [busy, setBusy] = useState<null | "send" | "save" | "discard" | "regen">(null);
  const [error, setError] = useState<string | null>(null);

  const dirty = body !== draft.body || subject !== (draft.subject ?? "");
  const canSend = sendWindow.can_send && body.trim().length > 0 && busy === null;
  const note = windowNote(sendWindow);

  async function run(kind: NonNullable<typeof busy>, fn: () => Promise<void>) {
    setBusy(kind);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="card p-4" data-testid="draft-editor">
      <div className="mb-3 flex items-center justify-between">
        <div className="text-sm font-medium">
          {draft.kind === "follow_up" ? "Follow-up draft" : "Reply draft"}
          <span className="ml-2 text-xs font-normal text-zinc-500">
            {draft.status === "edited" ? "edited by you" : "written by your agent"}
          </span>
        </div>
        <button
          className="btn btn-ghost text-xs"
          disabled={busy !== null}
          onClick={() => run("regen", props.onRegenerate)}
        >
          {busy === "regen" ? "Rewriting…" : "Rewrite"}
        </button>
      </div>

      {provider === "gmail" && (
        <input
          aria-label="Subject"
          className="input mb-2"
          placeholder="Subject (leave empty to reply in thread)"
          value={subject}
          onChange={(e) => setSubject(e.target.value)}
        />
      )}
      <textarea
        aria-label="Message"
        className="input min-h-40 resize-y font-[inherit] leading-relaxed"
        value={body}
        onChange={(e) => setBody(e.target.value)}
      />

      {note && (
        <p
          className={`mt-2 text-xs ${sendWindow.can_send ? "text-zinc-400" : "text-amber-300"}`}
          role="note"
        >
          {note}
        </p>
      )}
      {error && (
        <p className="mt-2 text-sm text-red-300" role="alert">
          {error}
        </p>
      )}

      <div className="mt-3 flex items-center gap-2">
        <button
          className="btn btn-primary"
          disabled={!canSend}
          onClick={() => run("send", () => props.onSend(body.trim(), subject.trim() || null))}
        >
          {busy === "send" ? "Sending…" : "Send"}
        </button>
        <button
          className="btn btn-ghost"
          disabled={!dirty || busy !== null}
          onClick={() => run("save", () => props.onSave(body, subject.trim() || null))}
        >
          {busy === "save" ? "Saving…" : "Save edits"}
        </button>
        {!sendWindow.can_send && (
          <button className="btn btn-ghost" onClick={() => navigator.clipboard?.writeText(body)}>
            Copy
          </button>
        )}
        <button
          className="btn btn-danger ml-auto"
          disabled={busy !== null}
          onClick={() => run("discard", props.onDiscard)}
        >
          Discard
        </button>
      </div>
      <p className="mt-2 text-xs text-zinc-500">Nothing is sent until you click Send.</p>
    </div>
  );
}
