import { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetchTrendsAudit } from "../api";
import { formatCount, formatShortAxisIN, humanizeLabel } from "../utils/format";

function PulsingDot({ cx, cy }) {
  if (typeof cx !== "number" || typeof cy !== "number") return null;
  return (
    <g>
      <circle cx={cx} cy={cy} r={10} fill="rgba(139, 92, 246, 0.28)">
        <animate attributeName="r" values="6;13;6" dur="1.8s" repeatCount="indefinite" />
        <animate attributeName="opacity" values="0.7;0.15;0.7" dur="1.8s" repeatCount="indefinite" />
      </circle>
      <circle cx={cx} cy={cy} r={4.5} fill="#F8FAFC" stroke="#8B5CF6" strokeWidth={2} />
    </g>
  );
}

export default function TrendsAuditView({ sessionId }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setError("");
    fetchTrendsAudit(sessionId)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [sessionId]);

  if (error) {
    return (
      <div className="rounded-2xl p-6 text-sm bg-amber-500/12 border border-amber-500/25 text-amber-300">
        {error}
      </div>
    );
  }
  if (!data) {
    return <div className="text-sm text-[#8E94A8] py-8">Loading Trend Scout &amp; Audit signals...</div>;
  }

  const trendRows = [...(data.niche_trends || [])]
    .sort((a, b) => a.forecast_growth_pct - b.forecast_growth_pct)
    .map((t) => ({
      ...t,
      name: humanizeLabel(t.topic_key),
      growthLabel: `${t.forecast_growth_pct > 0 ? "+" : ""}${t.forecast_growth_pct}%`,
    }));

  return (
    <div className="space-y-6 animate-in">
      {/* Niche Momentum + Views Curve Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="surface-card stagger-1 rounded-2xl p-5 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#F8FAFC]">
              Pre-Cutoff Niche Momentum (4-Week Forecast)
            </h2>
            <span className="text-xs text-[#8E94A8] tabular-nums">
              Cutoff: {data.cutoff_date?.slice(0, 10)}
            </span>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={trendRows}
                layout="vertical"
                margin={{ top: 4, right: 16, left: 4, bottom: 4 }}
              >
                <XAxis
                  type="number"
                  domain={[(min) => Math.min(Math.floor(min), -15), (max) => Math.max(Math.ceil(max), 15)]}
                  padding={{ left: 46, right: 44 }}
                  tickFormatter={(v) => `${v}%`}
                  tick={{ fontSize: 11, fill: "#8E94A8" }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  type="category"
                  dataKey="name"
                  width={114}
                  tick={{ fontSize: 11, fill: "#F8FAFC", fontWeight: 500 }}
                  axisLine={false}
                  tickLine={false}
                />
                <ReferenceLine x={0} stroke="rgba(255,255,255,0.18)" />
                <Tooltip
                  cursor={{ fill: "rgba(255,255,255,0.04)" }}
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const d = payload[0].payload;
                    return (
                      <div className="rounded-xl bg-[#121522]/95 border border-white/12 text-[#F8FAFC] px-3 py-2 text-xs shadow-2xl tabular-nums space-y-0.5">
                        <div className="font-semibold">
                          {d.name} · {d.label} ({d.growthLabel})
                        </div>
                        <div className="text-[#8E94A8]">
                          Recent 4w median: {formatCount(d.recent_4w_median_views)} views
                        </div>
                      </div>
                    );
                  }}
                />
                <Bar
                  dataKey="forecast_growth_pct"
                  radius={[4, 4, 4, 4]}
                  barSize={20}
                  isAnimationActive
                  animationDuration={800}
                >
                  {trendRows.map((entry, idx) => (
                    <Cell
                      key={idx}
                      fill={
                        entry.label === "Rising"
                          ? "#10B981"
                          : entry.label === "Cooling"
                          ? "#F59E0B"
                          : "#64748B"
                      }
                    />
                  ))}
                  <LabelList
                    dataKey="growthLabel"
                    content={(props) => {
                      const { x, y, width, height, value } = props;
                      if (value == null) return null;
                      const isNeg = String(value).startsWith("-");
                      const lx = isNeg ? Math.min(x, x + width) - 6 : Math.max(x, x + width) + 6;
                      return (
                        <text
                          x={lx}
                          y={y + height / 2 + 4}
                          textAnchor={isNeg ? "end" : "start"}
                          fill="#CBD5E1"
                          fontSize={11}
                          style={{ fontVariantNumeric: "tabular-nums" }}
                        >
                          {value}
                        </text>
                      );
                    }}
                  />
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Gradient Area Chart for Recent 4w Median Views by Niche */}
        <div className="surface-card stagger-2 rounded-2xl p-5 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#F8FAFC]">
              Recent 4-Week Niche Baseline Views
            </h2>
            <span className="text-xs text-[#8E94A8]">Pre-cutoff medians</span>
          </div>

          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={trendRows} margin={{ top: 10, right: 12, left: 0, bottom: 4 }}>
                <defs>
                  <linearGradient id="nicheLineGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                    <stop offset="0%" stopColor="#7C3AED" />
                    <stop offset="50%" stopColor="#EC4899" />
                    <stop offset="100%" stopColor="#FB923C" />
                  </linearGradient>
                  <linearGradient id="nicheFillGrad" x1="0%" y1="0%" x2="0%" y2="100%">
                    <stop offset="0%" stopColor="#8B5CF6" stopOpacity={0.35} />
                    <stop offset="65%" stopColor="#D946EF" stopOpacity={0.12} />
                    <stop offset="100%" stopColor="#FB923C" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                <XAxis
                  dataKey="name"
                  tick={{ fontSize: 10, fill: "#8E94A8" }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tickFormatter={(v) => formatShortAxisIN(v)}
                  tick={{ fontSize: 11, fill: "#8E94A8" }}
                  axisLine={false}
                  tickLine={false}
                  width={46}
                />
                <Tooltip
                  cursor={{ stroke: "rgba(255,255,255,0.18)", strokeWidth: 1 }}
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const d = payload[0].payload;
                    return (
                      <div className="rounded-xl bg-[#121522]/95 border border-white/12 text-[#F8FAFC] px-3 py-2 text-xs shadow-2xl tabular-nums space-y-0.5">
                        <div className="font-semibold">{d.name}</div>
                        <div className="text-[#E9D5FF]">
                          {formatCount(d.recent_4w_median_views)} median views
                        </div>
                        <div className="text-[#8E94A8]">Momentum: {d.growthLabel}</div>
                      </div>
                    );
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="recent_4w_median_views"
                  stroke="url(#nicheLineGrad)"
                  strokeWidth={2.5}
                  fill="url(#nicheFillGrad)"
                  activeDot={<PulsingDot />}
                  isAnimationActive
                  animationDuration={850}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Audit Verification Signals */}
      <div className="surface-card stagger-2 rounded-2xl overflow-hidden">
        <div className="px-5 py-3.5 bg-white/[0.03] border-b border-white/[0.06] flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#F8FAFC]">Campaign Auditor Signals</h2>
          <span className="text-xs text-[#8E94A8] tabular-nums">
            {data.audit_signals.length} flagged for verification
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse tabular-nums">
            <thead>
              <tr className="text-[11px] uppercase tracking-wider text-[#8E94A8] bg-white/[0.02]">
                <th className="py-2.5 px-5 font-medium">Creator</th>
                <th className="py-2.5 px-4 font-medium">Signal to Verify</th>
                <th className="py-2.5 px-4 font-medium text-right">Eng / Peer</th>
                <th className="py-2.5 px-4 font-medium text-right">Spike</th>
                <th className="py-2.5 px-5 font-medium text-right">Disposition</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] text-sm">
              {data.audit_signals.map((a) => (
                <tr key={a.creator_id} className="hover:bg-white/[0.03]">
                  <td className="py-3 px-5">
                    <div className="font-medium text-[#F8FAFC]">{a.creator_id}</div>
                    <div className="text-xs text-[#8E94A8]">{humanizeLabel(a.primary_niche)}</div>
                  </td>
                  <td className="py-3 px-4 text-xs text-[#8E94A8] max-w-md">
                    {a.signals[0]}
                  </td>
                  <td className="py-3 px-4 text-right text-[#F8FAFC]">{a.eng_peer_ratio}×</td>
                  <td className="py-3 px-4 text-right text-[#F8FAFC]">{a.view_spike_ratio}×</td>
                  <td className="py-3 px-5 text-right">
                    <span className="rounded-full bg-amber-500/15 border border-amber-500/25 text-amber-300 px-2.5 py-0.5 text-xs font-medium">
                      {a.disposition}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Resolved Agent Conflicts */}
      <div className="surface-card stagger-3 rounded-2xl overflow-hidden">
        <div className="px-5 py-3.5 bg-white/[0.03] border-b border-white/[0.06] flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#F8FAFC]">Resolved Agent Conflicts</h2>
          <span className="text-xs text-[#8E94A8] tabular-nums">
            {data.resolved_conflicts.length} resolved
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="text-[11px] uppercase tracking-wider text-[#8E94A8] bg-white/[0.02]">
                <th className="py-2.5 px-5 font-medium">Creator</th>
                <th className="py-2.5 px-4 font-medium">Resolution</th>
                <th className="py-2.5 px-5 font-medium">Rule &amp; Explanation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] text-sm">
              {data.resolved_conflicts.map((c) => (
                <tr key={c.creator_id} className="hover:bg-white/[0.03]">
                  <td className="py-3 px-5 align-top">
                    <div className="font-medium text-[#F8FAFC]">{c.creator_id}</div>
                    <div className="text-xs text-[#8E94A8]">{humanizeLabel(c.primary_niche)}</div>
                  </td>
                  <td className="py-3 px-4 align-top">
                    <span className="inline-block rounded-full bg-amber-500/15 border border-amber-500/25 text-amber-300 px-2.5 py-0.5 text-xs font-medium whitespace-nowrap">
                      {c.title}
                    </span>
                  </td>
                  <td className="py-3 px-5 text-xs text-[#8E94A8] leading-relaxed">
                    {c.explanation}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
