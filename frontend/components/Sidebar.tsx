"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { getSupabase } from "@/lib/supabase";

const NAV = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/inbox", label: "Inbox" },
  { href: "/leads", label: "Pipeline" },
  { href: "/bookings", label: "Bookings" },
  { href: "/connections", label: "Connections" },
  { href: "/onboarding", label: "Artist profile" },
];

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  return (
    <aside className="flex w-56 shrink-0 flex-col border-r border-white/10 bg-black/30 p-4">
      <Link href="/dashboard" className="mb-8 px-2 text-lg font-semibold tracking-tight">
        gtm<span className="text-accent">DJ</span>
      </Link>
      <nav className="flex flex-col gap-1">
        {NAV.map((n) => {
          const active = pathname === n.href || pathname.startsWith(`${n.href}/`);
          return (
            <Link
              key={n.href}
              href={n.href}
              className={`rounded-lg px-3 py-2 text-sm transition ${
                active ? "bg-white/10 text-white" : "text-zinc-400 hover:bg-white/5 hover:text-zinc-200"
              }`}
            >
              {n.label}
            </Link>
          );
        })}
      </nav>
      <button
        className="mt-auto rounded-lg px-3 py-2 text-left text-sm text-zinc-500 hover:text-zinc-300"
        onClick={async () => {
          await getSupabase().auth.signOut();
          router.replace("/login");
        }}
      >
        Sign out
      </button>
    </aside>
  );
}
