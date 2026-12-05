import { describe, expect, it, vi } from "vitest";
import { ApiError, createApi } from "@/lib/api";

function mockFetch(status: number, body: unknown) {
  return vi.fn<typeof fetch>(async () =>
    new Response(status === 204 ? null : JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

describe("api client", () => {
  it("sends the bearer token and JSON body", async () => {
    const f = mockFetch(200, { id: "d1", status: "sent" });
    const api = createApi(async () => "tok", "http://api.test", f);
    await api.sendDraft("d1", "Final text", "Re: gig");
    expect(f).toHaveBeenCalledWith("http://api.test/drafts/d1/send", {
      method: "POST",
      headers: { Authorization: "Bearer tok", "Content-Type": "application/json" },
      body: JSON.stringify({ body: "Final text", subject: "Re: gig" }),
    });
  });

  it("builds query strings", async () => {
    const f = mockFetch(200, []);
    const api = createApi(async () => "tok", "http://api.test", f);
    await api.listThreads("needs_reply");
    await api.regenerateDraft("t1", "follow_up");
    expect(f.mock.calls[0][0]).toBe("http://api.test/threads?view=needs_reply");
    expect(f.mock.calls[1][0]).toBe("http://api.test/threads/t1/drafts?kind=follow_up");
  });

  it("raises ApiError with the server's detail", async () => {
    const f = mockFetch(409, { detail: "Instagram's reply window has closed" });
    const api = createApi(async () => "tok", "http://api.test", f);
    await expect(api.sendDraft("d1", "x")).rejects.toMatchObject({
      status: 409,
      message: "Instagram's reply window has closed",
    });
  });

  it("refuses to call the API when signed out", async () => {
    const f = mockFetch(200, {});
    const api = createApi(async () => null, "http://api.test", f);
    await expect(api.getStats()).rejects.toBeInstanceOf(ApiError);
    expect(f).not.toHaveBeenCalled();
  });

  it("handles 204 responses", async () => {
    const api = createApi(async () => "tok", "http://api.test", mockFetch(204, null));
    await expect(api.disconnect("c1")).resolves.toBeUndefined();
  });
});
