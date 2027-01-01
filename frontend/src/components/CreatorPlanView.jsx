import { useState } from "react";
import { AlertCircle, ChevronRight } from "lucide-react";
import { formatCount, formatINR, humanizeLabel } from "../utils/format";
import CreatorInspectorDrawer from "./CreatorInspectorDrawer";
import PredictionRangeBar from "./PredictionRangeBar";

export default function CreatorPlanView({ planData }) {
  const [selectedCreator, setSelectedCreator] = useState(null);
  const { plan, session_id } = planData;
  const creators = plan.selected_creators || [];

  return (
    <div className="space-y-4 animate-in">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-lg font-semibold tracking-tight text-[#F8FAFC]">
          Recommended Creator Allocations
        </h1>
        <span className="text-xs text-[#8E94A8] tabular-nums">
          {creators.length} backed · {formatINR(plan.total_allocated_inr)} allocated · Click any row to inspect
        </span>
      </div>

      {creators.length === 0 ? (
        <div className="surface-card rounded-2xl p-8 text-center text-sm text-[#8E94A8]">
          No creators satisfied the active budget and exclusions. Adjust constraints in Scenario Studio.
        </div>
      ) : (
        <div className="surface-card rounded-2xl overflow-hidden stagger-1">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="text-[11px] uppercase tracking-wider text-[#8E94A8] bg-white/[0.03] border-b border-white/[0.06]">
                  <th className="py-3 px-5 font-medium">Creator</th>
                  <th className="py-3 px-4 font-medium">Niche &amp; Trend</th>
                  <th className="py-3 px-4 font-medium text-right">Posts</th>
                  <th className="py-3 px-4 font-medium text-right">Allocation</th>
                  <th className="py-3 px-5 font-medium">80% Views Forecast</th>
                  <th className="py-3 pr-4 w-8" />
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {creators.map((item) => {
                  const trendTone =
                    item.trend_label === "Rising"
                      ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/25"
                      : item.trend_label === "Cooling"
                      ? "bg-amber-500/15 text-amber-300 border border-amber-500/25"
                      : "bg-white/[0.06] text-[#8E94A8] border border-white/10";

                  return (
                    <tr
                      key={item.creator_id}
                      onClick={() => setSelectedCreator(item)}
                      className="hover:bg-white/[0.04] transition-colors cursor-pointer group"
                    >
                      <td className="py-4 px-5 align-middle">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-semibold text-[#F8FAFC]">
                            {item.creator_id}
                          </span>
                          {item.change_tag && (
                            <span className="rounded-full bg-violet-500/18 border border-violet-400/30 text-[#E9D5FF] px-2 py-0.5 text-[11px] font-medium">
                              {item.change_tag === "Added" ? "New" : item.change_tag}
                            </span>
                          )}
                          {item.agent_conflict && (
                            <span
                              title={item.agent_conflict.title}
                              className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 border border-amber-500/25 text-amber-300 px-2 py-0.5 text-[11px] font-medium"
                            >
                              <AlertCircle className="w-3 h-3" />
                              Conflict
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-[#8E94A8] tabular-nums mt-0.5">
                          {item.brand_fit_pct}% fit · {item.recent_eng_rate_pct}% eng
                        </div>
                      </td>

                      <td className="py-4 px-4 align-middle">
                        <div className="text-sm text-[#F8FAFC]">
                          {humanizeLabel(item.primary_niche)}
                        </div>
                        <span
                          className={`inline-block mt-1 rounded-full px-2 py-0.5 text-[11px] font-medium tabular-nums ${trendTone}`}
                        >
                          {item.trend_label}{" "}
                          {item.trend_growth_pct > 0
                            ? `+${item.trend_growth_pct}%`
                            : `${item.trend_growth_pct}%`}
                        </span>
                      </td>

                      <td className="py-4 px-4 align-middle text-right text-sm font-medium text-[#F8FAFC] tabular-nums">
                        {item.posts}
                      </td>

                      <td className="py-4 px-4 align-middle text-right tabular-nums">
                        <div className="text-sm font-semibold text-[#F8FAFC]">
                          {formatINR(item.total_cost_inr)}
                        </div>
                        <div className="text-xs text-[#8E94A8]">
                          {formatINR(item.simulated_fee_per_post_inr)} / post
                        </div>
                      </td>

                      <td className="py-4 px-5 align-middle">
                        <PredictionRangeBar
                          low={item.per_post_pred_views_low}
                          median={item.per_post_pred_views_median}
                          high={item.per_post_pred_views_high}
                          recentMedian={item.creator_recent_median_views}
                        />
                        <div className="text-[11px] text-[#8E94A8] tabular-nums mt-0.5">
                          Total: {formatCount(item.total_pred_views_median)} med
                        </div>
                      </td>

                      <td className="py-4 pr-4 align-middle text-right">
                        <ChevronRight className="w-4 h-4 text-[#8E94A8] group-hover:text-[#F8FAFC] transition-colors inline-block" />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <CreatorInspectorDrawer
        item={selectedCreator}
        sessionId={session_id}
        onClose={() => setSelectedCreator(null)}
      />
    </div>
  );
}
