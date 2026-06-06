import { cn } from "@/lib/utils";

const strategyColors: Record<string, string> = {
  factual: "bg-examai-yellow text-examai-black",
  conceptual: "bg-examai-purple text-white",
  numerical: "bg-blue-card text-examai-black border border-blue-200",
  multi_hop: "bg-examai-orange text-white",
  visual: "bg-green-card text-examai-black border border-green-200",
};

export default function StrategyBadge({ type, className }: { type: string; className?: string }) {
  return (
    <span className={cn("rounded-full px-3 py-1 text-xs font-medium inline-block", strategyColors[type] || "bg-examai-border text-examai-black", className)}>
      {type.replace("_", " ")}
    </span>
  );
}
