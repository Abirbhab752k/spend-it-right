import { formatCount } from "../utils/format";

export default function PredictionRangeBar({ low, median, high, recentMedian }) {
  const maxVal = Math.max(high, recentMedian, 1) * 1.1;
  const pct = (v) => Math.min(100, Math.max(0, (v / maxVal) * 100));

  const leftPct = pct(low);
  const rightPct = pct(high);
  const widthPct = Math.max(4, rightPct - leftPct);
  const medPct = pct(median);
  const recentPct = pct(recentMedian);

  return (
    <div
      className="w-full max-w-[230px]"
      title={`80% band: ${formatCount(low)}–${formatCount(high)} · Forecast median: ${formatCount(median)} · Usual median: ${formatCount(recentMedian)}`}
    >
      <div className="relative h-4 flex items-center">
        <div className="w-full h-1.5 rounded-full bg-white/10 relative">
          <div
            className="absolute top-0 h-1.5 rounded-full bg-gradient-to-r from-[#7C3AED]/75 via-[#A855F7]/75 to-[#FB923C]/80"
            style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
          />
          <div
            className="absolute -top-1 w-0.5 h-3.5 bg-[#94A3B8] rounded-full"
            style={{ left: `${recentPct}%` }}
          />
          <div
            className="absolute -top-0.5 w-2.5 h-2.5 -ml-1 rounded-full bg-[#F8FAFC] ring-2 ring-[#8B5CF6] shadow-[0_0_8px_rgba(139,92,246,0.85)]"
            style={{ left: `${medPct}%` }}
          />
        </div>
      </div>
      <div className="flex items-center justify-between text-[11px] text-[#8E94A8] tabular-nums">
        <span>{formatCount(low)}</span>
        <span className="font-medium text-[#F8FAFC]">{formatCount(median)}</span>
        <span>{formatCount(high)}</span>
      </div>
    </div>
  );
}
