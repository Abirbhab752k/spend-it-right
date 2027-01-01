import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { formatCount, formatINR, humanizeLabel } from "../utils/format";

const DIFF_STATUS_STYLES = {
  Added: "bg-emerald-500/15 text-emerald-300 border border-emerald-500/25",
  Dropped: "bg-white/[0.06] text-[#8E94A8] border border-white/10 line-through",
  Capped: "bg-amber-500/15 text-amber-300 border border-amber-500/25",
  Adjusted: "bg-violet-500/18 text-[#E9D5FF] border border-violet-400/25",
  Unchanged: "bg-transparent text-[#64748B]",
};

export default function ScenarioStudioView({ planData, onRefine, isBusy }) {
  const [message, setMessage] = useState("");
  const { plan, diff, history, response_message } = planData;
  const runnerUp = plan?.top_runner_up_id;

  const quickActions = [
    ...(runnerUp ? [`Why not ${runnerUp}?`] : []),
    "Cut the budget to ₹6,00,000",
    "Make this safer",
    "Prioritize engagement over views",
    "Reset plan",
  ];

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!message.trim() || isBusy) return;
    const txt = message.trim();
    setMessage("");
    onRefine(txt);
  };

  const rows = diff?.comparison_rows || [];

  return (
    <div className="space-y-6 animate-in">
      {/* Pushback Bar + Quick Actions */}
      <div className="surface-card rounded-2xl p-4 sm:p-5 space-y-3.5">
        <form onSubmit={handleSubmit} className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
          <input
            type="text"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Challenge the plan (e.g., Why not Creator_018?, Cut budget to ₹6,00,000, Drop Creator_014)"
            aria-label="Scenario pushback input"
            className="flex-1 surface-inset rounded-xl px-3.5 py-2.5 text-sm text-[#F8FAFC] placeholder:text-[#64748B] focus:outline-none focus:ring-2 focus:ring-violet-500/50"
          />
          <button
            type="submit"
            disabled={isBusy || !message.trim()}
            className="btn-gradient-pill inline-flex items-center justify-center gap-1.5 rounded-full text-sm font-medium px-5 py-2.5 cursor-pointer disabled:cursor-not-allowed"
          >
            {isBusy ? "Recalculating..." : "Apply"}
            <ArrowRight className="w-4 h-4" />
          </button>
        </form>

        <div className="flex flex-wrap gap-2">
          {quickActions.map((chip) => (
            <button
              key={chip}
              type="button"
              disabled={isBusy}
              onClick={() => onRefine(chip)}
              className="btn-glass rounded-full px-3 py-1 text-xs font-medium text-[#E2E8F0] cursor-pointer disabled:opacity-50"
            >
              {chip}
            </button>
          ))}
        </div>
      </div>

      {/* Tight Executive Outcome */}
      <div className="surface-card stagger-1 rounded-2xl p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <p className="text-sm font-medium text-[#F8FAFC] leading-relaxed max-w-2xl">
          {response_message}
        </p>
        <div className="flex items-center gap-5 shrink-0 text-right tabular-nums">
          <div>
            <div className="text-[11px] text-[#8E94A8]">Allocated</div>
            <div className="text-sm font-semibold text-[#F8FAFC]">
              {formatINR(plan.total_allocated_inr)}
            </div>
          </div>
          <div>
            <div className="text-[11px] text-[#8E94A8]">Views (Med)</div>
            <div className="text-sm font-semibold text-[#F8FAFC]">
              {formatCount(plan.total_pred_views_median)}
            </div>
          </div>
          <div>
            <div className="text-[11px] text-[#8E94A8]">Eng (Med)</div>
            <div className="text-sm font-semibold text-[#F8FAFC]">
              {formatCount(plan.total_pred_eng_median)}
            </div>
          </div>
        </div>
      </div>

      {/* Before vs. After Diff Table */}
      <div className="surface-card stagger-2 rounded-2xl overflow-hidden">
        <div className="px-5 py-3.5 bg-white/[0.03] border-b border-white/[0.06] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#F8FAFC]">Before vs. After Diff</h2>
          {diff?.budget_changed && (
            <span className="text-xs font-medium text-[#E9D5FF] tabular-nums">
              Budget: {formatINR(diff.budget_changed.from)} → {formatINR(diff.budget_changed.to)}
            </span>
          )}
        </div>

        {rows.length === 0 ? (
          <div className="p-6 text-sm text-[#8E94A8]">
            Run a pushback or budget adjustment above to compare creator changes side by side.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse tabular-nums">
              <thead>
                <tr className="text-[11px] uppercase tracking-wider text-[#8E94A8] bg-white/[0.02]">
                  <th className="py-2.5 px-5 font-medium">Creator</th>
                  <th className="py-2.5 px-4 font-medium">Status</th>
                  <th className="py-2.5 px-4 font-medium text-right">Posts</th>
                  <th className="py-2.5 px-4 font-medium text-right">Spend</th>
                  <th className="py-2.5 px-5 font-medium text-right">Median Views</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06] text-sm">
                {rows.map((r) => (
                  <tr key={r.creator_id} className="hover:bg-white/[0.03]">
                    <td className="py-3 px-5">
                      <div className="font-medium text-[#F8FAFC]">{r.creator_id}</div>
                      <div className="text-xs text-[#8E94A8]">{humanizeLabel(r.niche)}</div>
                    </td>
                    <td className="py-3 px-4">
                      <span
                        className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${
                          DIFF_STATUS_STYLES[r.status] || "text-[#8E94A8]"
                        }`}
                      >
                        {r.status}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-right text-[#F8FAFC]">
                      {r.before_posts === r.after_posts
                        ? r.after_posts
                        : `${r.before_posts} → ${r.after_posts}`}
                    </td>
                    <td className="py-3 px-4 text-right text-[#F8FAFC]">
                      {r.before_cost_inr === r.after_cost_inr
                        ? formatINR(r.after_cost_inr)
                        : `${formatINR(r.before_cost_inr)} → ${formatINR(r.after_cost_inr)}`}
                    </td>
                    <td className="py-3 px-5 text-right text-[#8E94A8]">
                      {r.before_views_median === r.after_views_median
                        ? formatCount(r.after_views_median)
                        : `${formatCount(r.before_views_median)} → ${formatCount(r.after_views_median)}`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Compact Scenario Turn Log */}
      {history?.length > 0 && (
        <div className="surface-card stagger-3 rounded-2xl p-5 space-y-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#64748B]">
            Scenario Log
          </h3>
          <div className="space-y-2">
            {[...history].reverse().map((t, idx) => (
              <div
                key={idx}
                className="surface-inset rounded-xl px-3.5 py-2.5 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-2"
              >
                <span className="font-medium text-[#F8FAFC]">{t.message}</span>
                <span className="text-[#8E94A8] sm:text-right">{t.response}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
