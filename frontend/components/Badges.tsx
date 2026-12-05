import { STAGE_LABEL } from "@/lib/format";
import type { Provider, Stage } from "@/lib/types";

const STAGE_COLOR: Record<Stage, string> = {
  new: "bg-sky-400/15 text-sky-300",
  qualifying: "bg-violet-400/15 text-violet-300",
  negotiating: "bg-amber-400/15 text-amber-300",
  booked: "bg-accent/20 text-accent",
  completed: "bg-emerald-400/15 text-emerald-300",
  lost: "bg-zinc-500/20 text-zinc-400",
  not_a_lead: "bg-zinc-500/10 text-zinc-500",
};

export function StageBadge({ stage }: { stage: Stage }) {
  return (
    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STAGE_COLOR[stage]}`}>
      {STAGE_LABEL[stage]}
    </span>
  );
}

export function ProviderBadge({ provider }: { provider: Provider }) {
  return provider === "instagram" ? (
    <span className="rounded bg-pink-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-pink-300">
      IG
    </span>
  ) : (
    <span className="rounded bg-red-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-red-300">
      Mail
    </span>
  );
}
