export default function ProgressBar({ value, max }: { value: number; max: number }) {
  const pct = max > 0 ? (value / max) * 100 : 0;
  return (
    <div className="h-2 rounded-full bg-progress-track w-full">
      <div className="h-2 rounded-full bg-examai-black transition-all" style={{ width: `${pct}%` }} />
    </div>
  );
}
