import { useState } from "react";
import { ArrowRight } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatCount, formatINR, formatShortAxisIN } from "../utils/format";

const RING_PALETTE = [
  "#7C3AED", // Electric Violet
  "#A78BFA", // Lilac
  "#FB923C", // Warm Amber-Orange
  "#EC4899", // Magenta Accent
  "#64748B", // Muted Blue-Slate
  "#6366F1", // Indigo
  "#38BDF8", // Cool Sky
];

function PulsingActiveDot({ cx, cy }) {
  if (typeof cx !== "number" || typeof cy !== "number") return null;
  return (
    <g>
      <circle cx={cx} cy={cy} r={10} fill="rgba(251, 146, 60, 0.25)">
        <animate attributeName="r" values="6;13;6" dur="1.8s" repeatCount="indefinite" />
        <animate attributeName="opacity" values="0.65;0.15;0.65" dur="1.8s" repeatCount="indefinite" />
      </circle>
      <circle
        cx={cx}
        cy={cy}
        r={4.5}
        fill="#F8FAFC"
        stroke="#FB923C"
        strokeWidth={2}
      />
    </g>
  );
}

export default function OverviewView({ planData, onRefine, onNavigate, isBusy }) {
  const [quickInput, setQuickInput] = useState("");
  const { plan, parsed_goal, clarifying_question } = planData;

  const creators = plan.selected_creators || [];
  const totalPosts = creators.reduce((acc, s) => acc + s.posts, 0);
  const utilPct = Math.min(100, Math.max(0, plan.utilization_pct || 0));

  const chartData = creators.map((c, idx) => ({
    creator_id: c.creator_id,
    cost: c.total_cost_inr,
    views: c.total_pred_views_median,
    viewsLow: c.total_pred_views_low,
    viewsHigh: c.total_pred_views_high,
    sharePct:
      plan.total_allocated_inr > 0
        ? Math.round((c.total_cost_inr / plan.total_allocated_inr) * 1000) / 10
        : 0,
    posts: c.posts,
    color: RING_PALETTE[idx % RING_PALETTE.length],
  }));

  const handleQuickRun = (e) => {
    e.preventDefault();
    if (!quickInput.trim() || isBusy) return;
    const text = quickInput.trim();
    setQuickInput("");
    onRefine(text);
  };

  return (
    <div className="space-y-6 animate-in">
      {/* Compact Command Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="text-sm text-[#8E94A8]">
          <span className="font-semibold text-[#F8FAFC]">{parsed_goal.product}</span>
          {" · "}
          <span>{parsed_goal.target_audience}</span>
          {" · "}
          <span className="capitalize text-[#C4B5FD]">{plan.risk_mode}</span>
        </div>

        <form
          onSubmit={handleQuickRun}
          className="flex-1 max-w-md flex items-center gap-2 surface-card rounded-full p-1.5 pl-4 focus-within:border-violet-400/45"
        >
          <input
            type="text"
            value={quickInput}
            onChange={(e) => setQuickInput(e.target.value)}
            placeholder="Adjust budget, risk, or ask why not a creator..."
            aria-label="Quick campaign command"
            className="flex-1 bg-transparent py-1 text-sm text-[#F8FAFC] placeholder:text-[#64748B] focus:outline-none"
          />
          <button
            type="submit"
            disabled={isBusy || !quickInput.trim()}
            className="btn-gradient-pill rounded-full text-xs font-medium px-4 py-1.5 cursor-pointer disabled:cursor-not-allowed"
          >
            {isBusy ? "Running..." : "Update"}
          </button>
        </form>
      </div>

      {clarifying_question && (
        <div className="rounded-xl bg-amber-500/12 border border-amber-500/25 px-4 py-2.5 text-xs text-amber-300">
          {clarifying_question}
        </div>
      )}

      {planData.action_executed && planData.action_executed !== "create_plan" && planData.response_message && (
        <div className="surface-inset rounded-xl px-4 py-2.5 text-xs text-[#F8FAFC] flex items-center justify-between gap-3">
          <span className="tabular-nums">{planData.response_message}</span>
          <button
            type="button"
            onClick={() => onNavigate("scenario")}
            className="text-[#C4B5FD] hover:text-[#F8FAFC] font-medium shrink-0 cursor-pointer"
          >
            View diff →
          </button>
        </div>
      )}

      {/* 3 Frosted Glass KPI Surfaces */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="surface-card surface-card-interactive stagger-1 rounded-2xl p-5 flex flex-col justify-between gap-3">
          <div className="text-xs font-medium text-[#8E94A8]">Allocated Spend (Simulated)</div>
          <div className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#F8FAFC] tabular-nums">
            {formatINR(plan.total_allocated_inr)}
          </div>
          <div className="space-y-2">
            <div className="h-1.5 w-full rounded-full bg-white/10 overflow-hidden">
              <div
                className="h-full rounded-full bg-gradient-to-r from-[#7C3AED] via-[#A855F7] to-[#FB923C] transition-all duration-500"
                style={{ width: `${utilPct}%` }}
              />
            </div>
            <div className="text-xs text-[#8E94A8] tabular-nums">
              {utilPct.toFixed(1)}% of {formatINR(plan.budget_inr)} · {creators.length} creators · {totalPosts} posts
            </div>
          </div>
        </div>

        <div className="surface-card surface-card-interactive stagger-2 rounded-2xl p-5 flex flex-col justify-between gap-3">
          <div className="text-xs font-medium text-[#8E94A8]">Expected Views (Median)</div>
          <div className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#F8FAFC] tabular-nums">
            {formatCount(plan.total_pred_views_median)}
          </div>
          <div className="text-xs text-[#8E94A8] tabular-nums">
            80% range: {formatCount(plan.total_pred_views_low)} – {formatCount(plan.total_pred_views_high)}
          </div>
        </div>

        <div className="surface-card surface-card-interactive stagger-3 rounded-2xl p-5 flex flex-col justify-between gap-3">
          <div className="text-xs font-medium text-[#8E94A8]">Expected Engagement (Median)</div>
          <div className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#F8FAFC] tabular-nums">
            {formatCount(plan.total_pred_eng_median)}
          </div>
          <div className="text-xs text-[#8E94A8] tabular-nums">
            80% range: {formatCount(plan.total_pred_eng_low)} – {formatCount(plan.total_pred_eng_high)}
          </div>
        </div>
      </div>

      {/* Animated Spend Donut & Gradient Forecast Curve */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 stagger-2">
        {/* Donut / Ring Breakdown */}
        <div className="surface-card rounded-2xl p-5 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#F8FAFC]">Spend Share by Creator</h2>
            <span className="text-xs text-[#8E94A8]">
              35% cap {plan.diversification_cap_enforced ? "enforced" : "relaxed"}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-[200px_1fr] items-center gap-4">
            <div className="relative h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={chartData}
                    dataKey="cost"
                    nameKey="creator_id"
                    cx="50%"
                    cy="50%"
                    innerRadius={56}
                    outerRadius={82}
                    paddingAngle={3}
                    stroke="rgba(9,10,16,0.75)"
                    strokeWidth={2}
                    isAnimationActive
                    animationDuration={850}
                  >
                    {chartData.map((entry) => (
                      <Cell key={entry.creator_id} fill={entry.color} />
                    ))}
                  </Pie>
                  <Tooltip
                    content={({ active, payload }) => {
                      if (!active || !payload?.length) return null;
                      const d = payload[0].payload;
                      return (
                        <div className="rounded-xl bg-[#121522]/95 border border-white/12 text-[#F8FAFC] px-3 py-2 text-xs shadow-2xl tabular-nums space-y-0.5">
                          <div className="font-semibold">{d.creator_id}</div>
                          <div>
                            {formatINR(d.cost)} ({d.sharePct}%)
                          </div>
                          <div className="text-[#8E94A8]">
                            {d.posts} {d.posts === 1 ? "post" : "posts"}
                          </div>
                        </div>
                      );
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
              <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center tabular-nums">
                <span className="text-[10px] uppercase tracking-wider text-[#8E94A8]">Total</span>
                <span className="text-sm font-semibold text-[#F8FAFC]">
                  {formatINR(plan.total_allocated_inr)}
                </span>
              </div>
            </div>

            <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
              {chartData.map((d) => (
                <div
                  key={d.creator_id}
                  className="surface-inset rounded-xl px-3 py-2 flex items-center justify-between gap-2 text-xs tabular-nums"
                >
                  <span className="inline-flex items-center gap-2 min-w-0">
                    <span
                      className="w-2.5 h-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: d.color }}
                    />
                    <span className="font-medium text-[#F8FAFC] truncate">{d.creator_id}</span>
                  </span>
                  <span className="text-[#8E94A8] shrink-0">
                    {formatINR(d.cost)} · {d.sharePct}%
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Gradient Area/Line Forecast by Creator */}
        <div className="surface-card rounded-2xl p-5 sm:p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#F8FAFC]">Expected Median Views Curve</h2>
            <span className="text-xs text-[#8E94A8]">Hover for 80% forecast range</span>
          </div>

          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={chartData} margin={{ top: 10, right: 12, left: 0, bottom: 4 }}>
                <defs>
                  <linearGradient id="viewsStrokeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                    <stop offset="0%" stopColor="#7C3AED" />
                    <stop offset="52%" stopColor="#EC4899" />
                    <stop offset="100%" stopColor="#FB923C" />
                  </linearGradient>
                  <linearGradient id="viewsFillGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stopColor="#7C3AED" stopOpacity={0.36} />
                    <stop offset="55%" stopColor="#D946EF" stopOpacity={0.18} />
                    <stop offset="100%" stopColor="#FB923C" stopOpacity={0.04} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                <XAxis
                  dataKey="creator_id"
                  tick={{ fontSize: 11, fill: "#8E94A8" }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tickFormatter={(v) => formatShortAxisIN(v)}
                  tick={{ fontSize: 11, fill: "#8E94A8" }}
                  axisLine={false}
                  tickLine={false}
                  width={48}
                />
                <Tooltip
                  cursor={{ stroke: "rgba(255,255,255,0.18)", strokeWidth: 1 }}
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const d = payload[0].payload;
                    return (
                      <div className="rounded-xl bg-[#121522]/95 border border-white/12 text-[#F8FAFC] px-3 py-2 text-xs shadow-2xl tabular-nums space-y-0.5">
                        <div className="font-semibold">{d.creator_id}</div>
                        <div className="text-[#E9D5FF]">{formatCount(d.views)} median views</div>
                        <div className="text-[#8E94A8]">
                          80%: {formatCount(d.viewsLow)} – {formatCount(d.viewsHigh)}
                        </div>
                      </div>
                    );
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="views"
                  stroke="url(#viewsStrokeGrad)"
                  strokeWidth={2.5}
                  fill="url(#viewsFillGrad)"
                  activeDot={<PulsingActiveDot />}
                  isAnimationActive
                  animationDuration={900}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Subtle Quick Jumps */}
      <div className="flex flex-wrap items-center gap-3 stagger-3">
        <button
          type="button"
          onClick={() => onNavigate("creators")}
          className="btn-glass inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium cursor-pointer"
        >
          Inspect {creators.length} Creators
          <ArrowRight className="w-4 h-4 text-[#C4B5FD]" />
        </button>
        <button
          type="button"
          onClick={() => onNavigate("scenario")}
          className="btn-glass inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-sm font-medium cursor-pointer"
        >
          Challenge in Scenario Studio
          <ArrowRight className="w-4 h-4 text-[#FB923C]" />
        </button>
      </div>
    </div>
  );
}
