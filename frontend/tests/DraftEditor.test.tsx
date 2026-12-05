import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DraftEditor, type DraftEditorProps } from "@/components/DraftEditor";
import type { Draft } from "@/lib/types";

const draft: Draft = {
  id: "d1", thread_id: "t1", lead_id: "l1", kind: "reply", subject: null,
  body: "Hey! Jan 17 works.", status: "pending", created_by: "agent", sent_at: null,
  created_at: "2026-12-04T00:00:00Z", updated_at: "2026-12-04T00:00:00Z",
};

function setup(over: Partial<DraftEditorProps> = {}) {
  const props: DraftEditorProps = {
    draft,
    provider: "instagram",
    sendWindow: { can_send: true, window: "standard", closes_at: null },
    onSend: vi.fn(async () => {}),
    onSave: vi.fn(async () => {}),
    onDiscard: vi.fn(async () => {}),
    onRegenerate: vi.fn(async () => {}),
    ...over,
  };
  render(<DraftEditor {...props} />);
  return props;
}

describe("DraftEditor", () => {
  it("never sends until the DJ clicks Send, and sends the edited text", async () => {
    const user = userEvent.setup();
    const props = setup();
    const box = screen.getByLabelText("Message");
    await user.clear(box);
    await user.type(box, "Jan 17 works, my fee is $900.");
    expect(props.onSend).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(props.onSend).toHaveBeenCalledWith("Jan 17 works, my fee is $900.", null);
  });

  it("disables Send when Instagram's window is closed and offers Copy", () => {
    setup({ sendWindow: { can_send: false, window: "closed", closes_at: null } });
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(/reply in the Instagram app/);
  });

  it("disables Send for an empty message", async () => {
    const user = userEvent.setup();
    setup();
    await user.clear(screen.getByLabelText("Message"));
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("shows the subject field only for email and passes it on send", async () => {
    const user = userEvent.setup();
    const props = setup({ provider: "gmail", sendWindow: { can_send: true, window: "always", closes_at: null } });
    await user.type(screen.getByLabelText("Subject"), "Jan 17 booking");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(props.onSend).toHaveBeenCalledWith("Hey! Jan 17 works.", "Jan 17 booking");
  });

  it("only enables Save edits after a change", async () => {
    const user = userEvent.setup();
    const props = setup();
    const save = screen.getByRole("button", { name: "Save edits" });
    expect(save).toBeDisabled();
    await user.type(screen.getByLabelText("Message"), " See you there");
    await user.click(save);
    expect(props.onSave).toHaveBeenCalledWith("Hey! Jan 17 works. See you there", null);
  });

  it("shows send errors from the server", async () => {
    const user = userEvent.setup();
    setup({ onSend: vi.fn(async () => { throw new Error("provider error: boom"); }) });
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("provider error: boom");
  });
});
