"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { getSupabase } from "@/lib/supabase";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMessage(null);
    const auth = getSupabase().auth;
    const { data, error } =
      mode === "signin"
        ? await auth.signInWithPassword({ email, password })
        : await auth.signUp({ email, password });
    setBusy(false);
    if (error) return setMessage(error.message);
    if (data.session) router.replace(mode === "signup" ? "/onboarding" : "/dashboard");
    else setMessage("Check your email to confirm your account, then sign in.");
  }

  async function google() {
    await getSupabase().auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: `${window.location.origin}/dashboard` },
    });
  }

  return (
    <div className="grid min-h-screen place-items-center p-6">
      <div className="w-full max-w-sm">
        <h1 className="mb-1 text-3xl font-semibold tracking-tight">
          gtm<span className="text-accent">DJ</span>
        </h1>
        <p className="mb-8 text-sm text-zinc-400">
          Every booking inquiry in one place. Replies drafted for you. You hit send.
        </p>
        <form onSubmit={submit} className="card space-y-4 p-6">
          <div>
            <label className="label" htmlFor="email">Email</label>
            <input id="email" type="email" required className="input" value={email}
              onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="password">Password</label>
            <input id="password" type="password" required minLength={8} className="input"
              value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          {message && <p className="text-sm text-amber-300">{message}</p>}
          <button className="btn btn-primary w-full" disabled={busy}>
            {mode === "signin" ? "Sign in" : "Create account"}
          </button>
          <button type="button" className="btn btn-ghost w-full" onClick={google}>
            Continue with Google
          </button>
        </form>
        <button
          className="mt-4 w-full text-center text-sm text-zinc-400 hover:text-zinc-200"
          onClick={() => setMode(mode === "signin" ? "signup" : "signin")}
        >
          {mode === "signin" ? "New here? Create an account" : "Have an account? Sign in"}
        </button>
      </div>
    </div>
  );
}
