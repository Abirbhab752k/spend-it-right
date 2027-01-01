import { useEffect, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { fetchEvidence, getChartUrl } from "../api";
import { formatCount, formatShortAxisIN, humanizeLabel } from "../utils/format";

export default function EvidenceView() {
  const [evidence, setEvidence] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    fetchEvidence()
      .then((res) => {
        if (active) setEvidence(res);
      })
      .catch((err) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, []);

  if (error) {
    return (
      <div className="rounded-2xl p-6 text-sm bg-amber-500/12 border border-amber-500/25 text-amber-300">
        {error}
      </div>
    );
  }
  if (!evidence) {
    return <div className="text-sm text-[#8E94A8] py-8">Loading validation evidence...</div>;
  }

  const backtestRows = Object.keys(evidence.portfolio_backtest || {})
    .sort((a, b) => Number(b) - Number(a))
    .map((k) => {
      const item = evidence.portfolio_backtest[k];
      return {
        budget: item.budget_formatted,
        Optimizer: item.optimizer.realized_views,
        MostFollowed: item.most_followed_baseline.realized_views,
        viewsLift: item.views_lift_vs_most_followed_pct,
        engLift: item.engagement_lift_vs_most_followed_pct,
      };
    });

  const testRowCount = evidence.temporal_split?.test_rows;
  const llm = evidence.baselines?.llm_zero_shot;
  const sameSampleIntel = llm?.intel_on_same_sample;

  return (
    <div className="space-y-6 animate-in">
      {evidence.is_bootstrap && (
        <div className="rounded-xl bg-amber-500/12 border border-amber-500/25 px-4 py-3 text-xs text-amber-300">
          <strong className="font-semibold">Bootstrap fixture metrics: </strong>
          {evidence.bootstrap_disclaimer}
        </div>
      )}

      {/* Dataset & Provenance Metadata */}
      <section className="surface-card stagger-1 rounded-2xl p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#F8FAFC]">
            Dataset &amp; Provenance
          </h2>
          <span className="surface-inset rounded-full text-[#C4B5FD] px-2.5 py-0.5 text-xs font-medium">
            {evidence.source || "YouTube Data API v3"} · {evidence.data_mode}
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
          <div className="surface-inset rounded-xl p-3">
            <div className="text-xs text-[#8E94A8]">Creators</div>
            <div className="text-lg font-semibold text-[#F8FAFC] mt-0.5">
              {formatCount(evidence.total_creators)}
            </div>
          </div>
          <div className="surface-inset rounded-xl p-3">
            <div className="text-xs text-[#8E94A8]">Valid Posts</div>
            <div className="text-lg font-semibold text-[#F8FAFC] mt-0.5">
              {formatCount(evidence.total_posts)}
            </div>
          </div>
          <div className="surface-inset rounded-xl p-3">
            <div className="text-xs text-[#8E94A8]">Date Window</div>
            <div className="text-xs font-semibold text-[#F8FAFC] mt-1.5">
              {evidence.date_span ? `${evidence.date_span.start} → ${evidence.date_span.end}` : "—"}
            </div>
          </div>
          <div className="surface-inset rounded-xl p-3">
            <div className="text-xs text-[#8E94A8]">Planning Cutoff</div>
            <div className="text-xs font-semibold text-[#F8FAFC] mt-1.5">
              {evidence.temporal_split?.cutoff_date?.slice(0, 10) || "—"}
            </div>
          </div>
        </div>

        {(evidence.niche_split || evidence.format_split) && (
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(evidence.niche_split || {}).map(([k, v]) => (
              <span
                key={k}
                className="surface-inset rounded-full text-[#8E94A8] px-2.5 py-0.5 text-[11px] tabular-nums"
              >
                {humanizeLabel(k)}: {formatCount(v)}
              </span>
            ))}
            {Object.entries(evidence.format_split || {}).map(([k, v]) => (
              <span
                key={k}
                className="rounded-full bg-violet-500/15 border border-violet-400/25 text-[#E9D5FF] px-2.5 py-0.5 text-[11px] tabular-nums"
              >
                {humanizeLabel(k)}: {formatCount(v)}
              </span>
            ))}
          </div>
        )}

        <div className="text-xs text-[#8E94A8] space-y-1">
          <p>
            <strong className="text-[#F8FAFC]">2026-11-16 Co-Views Shift:</strong>{" "}
            {formatCount(evidence.post_coview_change_count || 0)} posts flagged{" "}
            <code className="text-[#E9D5FF]">post_coview_change=true</code>{" "}
            (YouTube TV co-view attribution window).
          </p>
          <p>
            <strong className="text-[#F8FAFC]">Anonymization:</strong>{" "}
            All real creator handles, names, and channel IDs are stripped into persistent{" "}
            <code className="text-[#E9D5FF]">Creator_XXX</code> IDs; raw lookups stay strictly in gitignored{" "}
            <code className="text-[#E9D5FF]">data/private_creator_map.json</code>.
          </p>
        </div>
      </section>

      {/* Check 1: Temporal Split & Leakage */}
      <section className="surface-card stagger-2 rounded-2xl p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#F8FAFC]">
            1. Temporal Split &amp; Past-Only Feature Guardrail
          </h2>
          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 px-2.5 py-0.5 text-xs font-medium">
            <CheckCircle2 className="w-3.5 h-3.5" />
            {evidence.temporal_split.past_only_leakage_check_passed ? "Zero Leakage Verified" : "Check"}
          </span>
        </div>

        <div className="grid grid-cols-3 gap-2.5 sm:gap-3 tabular-nums">
          <div className="surface-inset rounded-xl p-3 sm:p-3.5">
            <div className="text-[11px] sm:text-xs text-[#8E94A8]">Train (Oldest)</div>
            <div className="text-base sm:text-xl font-semibold text-[#F8FAFC] mt-0.5">
              {formatCount(evidence.temporal_split.train_rows)}
            </div>
          </div>
          <div className="surface-inset rounded-xl p-3 sm:p-3.5">
            <div className="text-[11px] sm:text-xs text-[#8E94A8]">Conformal Cal</div>
            <div className="text-base sm:text-xl font-semibold text-[#F8FAFC] mt-0.5">
              {formatCount(evidence.temporal_split.val_rows)}
            </div>
          </div>
          <div className="surface-inset rounded-xl p-3 sm:p-3.5">
            <div className="text-[11px] sm:text-xs text-[#8E94A8]">Held-Out Test</div>
            <div className="text-base sm:text-xl font-semibold text-[#F8FAFC] mt-0.5">
              {formatCount(evidence.temporal_split.test_rows)}
            </div>
          </div>
        </div>

        <p className="text-xs text-[#8E94A8]">
          <strong className="text-[#F8FAFC]">Static snapshot caveat:</strong>{" "}
          {evidence.temporal_split.static_snapshot_caveat}
        </p>
      </section>

      {/* Check 2: Model vs Baselines */}
      <section className="surface-card stagger-2 rounded-2xl overflow-hidden">
        <div className="px-5 py-3.5 bg-white/[0.03] border-b border-white/[0.06] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#F8FAFC]">
            2. Held-Out Accuracy vs. Baselines
          </h2>
          <span className="text-xs text-[#8E94A8] tabular-nums">
            Full test set: n={formatCount(testRowCount)} posts
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse tabular-nums text-sm">
            <thead>
              <tr className="text-[11px] uppercase tracking-wider text-[#8E94A8] bg-white/[0.02]">
                <th className="py-2.5 px-5 font-medium">Model &amp; Evaluation Slice</th>
                <th className="py-2.5 px-4 font-medium text-right">MAE</th>
                <th className="py-2.5 px-4 font-medium text-right">Safe MAPE</th>
                <th className="py-2.5 px-4 font-medium text-right">WAPE</th>
                <th className="py-2.5 px-5 font-medium text-right">Spearman ρ</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06]">
              <tr className="bg-violet-500/[0.06]">
                <td className="py-3 px-5 font-semibold text-[#F8FAFC]">
                  Influencer Intel (Quantile + CQR · all {formatCount(testRowCount)})
                </td>
                <td className="py-3 px-4 text-right text-[#F8FAFC]">
                  {formatCount(evidence.baselines.influencer_intel.mae)}
                </td>
                <td className="py-3 px-4 text-right text-[#F8FAFC]">
                  {evidence.baselines.influencer_intel.safe_mape_pct}%
                </td>
                <td className="py-3 px-4 text-right text-[#F8FAFC]">
                  {evidence.baselines.influencer_intel.wape_pct}%
                </td>
                <td className="py-3 px-5 text-right text-[#C4B5FD] font-semibold">
                  {evidence.baselines.influencer_intel.spearman_r.toFixed(3)}
                </td>
              </tr>
              <tr>
                <td className="py-3 px-5 text-[#8E94A8]">
                  Creator Rolling Avg (Recent 5 · all {formatCount(testRowCount)})
                </td>
                <td className="py-3 px-4 text-right text-[#F8FAFC]">
                  {formatCount(evidence.baselines.rolling_average.mae)}
                </td>
                <td className="py-3 px-4 text-right text-[#F8FAFC]">
                  {evidence.baselines.rolling_average.safe_mape_pct}%
                </td>
                <td className="py-3 px-4 text-right text-[#F8FAFC]">
                  {evidence.baselines.rolling_average.wape_pct}%
                </td>
                <td className="py-3 px-5 text-right text-[#8E94A8]">
                  {evidence.baselines.rolling_average.spearman_r.toFixed(3)}
                </td>
              </tr>
              {llm?.status === "completed" ? (
                <>
                  {sameSampleIntel && (
                    <tr className="bg-emerald-500/[0.05] border-t-2 border-white/[0.12]">
                      <td className="py-3 px-5 font-medium text-[#F8FAFC]">
                        <span className="inline-flex flex-wrap items-center gap-2">
                          <span>Influencer Intel (same n={llm.n_samples} sample)</span>
                          <span className="rounded-full bg-emerald-500/15 border border-emerald-500/25 text-emerald-300 px-2 py-0.5 text-[10px] font-medium">
                            Apples-to-apples
                          </span>
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right font-semibold text-[#F8FAFC]">
                        {formatCount(sameSampleIntel.mae)}
                      </td>
                      <td className="py-3 px-4 text-right text-[#F8FAFC]">
                        {sameSampleIntel.safe_mape_pct}%
                      </td>
                      <td className="py-3 px-4 text-right font-semibold text-[#10B981]">
                        {sameSampleIntel.wape_pct}%
                      </td>
                      <td className="py-3 px-5 text-right text-[#C4B5FD]">
                        {sameSampleIntel.spearman_r.toFixed(3)}
                      </td>
                    </tr>
                  )}
                  <tr>
                    <td className="py-3 px-5 text-[#8E94A8]">
                      LLM Zero-Shot ({llm.model} · same n={llm.n_samples} sample)
                    </td>
                    <td className="py-3 px-4 text-right text-[#F8FAFC]">
                      {formatCount(llm.metrics.mae)}
                    </td>
                    <td className="py-3 px-4 text-right text-[#F8FAFC]">
                      {llm.metrics.safe_mape_pct}%
                    </td>
                    <td className="py-3 px-4 text-right text-[#F8FAFC]">
                      {llm.metrics.wape_pct}%
                    </td>
                    <td className="py-3 px-5 text-right text-[#8E94A8]">
                      {llm.metrics.spearman_r.toFixed(3)}
                    </td>
                  </tr>
                </>
              ) : (
                <tr>
                  <td colSpan={5} className="py-3 px-5 text-xs text-[#64748B]">
                    LLM Zero-Shot baseline: {llm?.status} ({llm?.reason})
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        {llm?.status === "completed" && (
          <div className="px-5 py-2.5 bg-white/[0.02] border-t border-white/[0.06] text-[11px] text-[#8E94A8]">
            Top two rows evaluate all {formatCount(testRowCount)} post-cutoff uploads; the paired lower rows isolate the identical n={llm.n_samples} stratified held-out sample.
          </div>
        )}
      </section>

      {/* Check 3: Calibration */}
      <section className="surface-card stagger-3 rounded-2xl p-5 sm:p-6 space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-[#F8FAFC]">
            3. Split Conformal 80% Calibration
          </h2>
          <span className="text-sm font-semibold text-[#C4B5FD] tabular-nums">
            {evidence.calibration.empirical_coverage_pct}% empirical
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 tabular-nums">
          <div className="surface-inset rounded-xl p-3.5">
            <div className="text-xs text-[#8E94A8]">Sparse History</div>
            <div className="text-base font-semibold text-[#F8FAFC] mt-0.5">
              {evidence.calibration.slices.sparse_history.empirical_coverage_pct}% (n=
              {evidence.calibration.slices.sparse_history.count})
            </div>
          </div>
          <div className="surface-inset rounded-xl p-3.5">
            <div className="text-xs text-[#8E94A8]">Experienced Creators</div>
            <div className="text-base font-semibold text-[#F8FAFC] mt-0.5">
              {evidence.calibration.slices.experienced.empirical_coverage_pct}% (n=
              {evidence.calibration.slices.experienced.count})
            </div>
          </div>
          <div className="surface-inset rounded-xl p-3.5 col-span-2 sm:col-span-1">
            <div className="text-xs text-[#8E94A8]">Mean Interval Width</div>
            <div className="text-base font-semibold text-[#F8FAFC] mt-0.5">
              {formatCount(evidence.calibration.mean_width_views)}
            </div>
          </div>
        </div>

        {evidence.charts?.includes("reports/charts/calibration_coverage.png") && (
          <div className="rounded-xl overflow-hidden border border-white/10 bg-white/95 p-1">
            <img
              src={getChartUrl("reports/charts/calibration_coverage.png")}
              alt="Split conformal calibration coverage chart"
              className="w-full rounded-lg"
            />
          </div>
        )}
      </section>

      {/* Check 4: Portfolio Backtest + Failure Cases */}
      <section className="surface-card stagger-3 rounded-2xl p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#F8FAFC]">
            4. Portfolio Backtest: Optimizer vs. Most-Followed Creators
          </h2>
          <div className="flex items-center gap-4 text-xs text-[#8E94A8]">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-xs bg-gradient-to-tr from-[#7C3AED] to-[#FB923C] inline-block" />
              Optimizer
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-xs bg-[#475569] inline-block" />
              Most-Followed
            </span>
          </div>
        </div>

        <div className="h-60 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={backtestRows}>
              <defs>
                <linearGradient id="optBarGrad" x1="0%" y1="0%" x2="0%" y2="100%">
                  <stop offset="0%" stopColor="#FB923C" />
                  <stop offset="55%" stopColor="#8B5CF6" />
                  <stop offset="100%" stopColor="#6D28D9" />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
              <XAxis
                dataKey="budget"
                interval={0}
                tick={{ fontSize: 12, fill: "#F8FAFC" }}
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
                cursor={{ fill: "rgba(255,255,255,0.04)" }}
                content={({ active, payload }) => {
                  if (!active || !payload?.length) return null;
                  const row = payload[0].payload;
                  return (
                    <div className="rounded-xl bg-[#121522]/95 border border-white/12 text-[#F8FAFC] px-3 py-2 text-xs shadow-2xl tabular-nums space-y-0.5">
                      <div className="font-semibold">{row.budget} Portfolio</div>
                      <div className="text-[#E9D5FF]">
                        Optimizer: {formatCount(row.Optimizer)} views
                      </div>
                      <div className="text-[#8E94A8]">
                        Most-Followed: {formatCount(row.MostFollowed)} views
                      </div>
                    </div>
                  );
                }}
              />
              <Bar
                dataKey="Optimizer"
                fill="url(#optBarGrad)"
                radius={[6, 6, 0, 0]}
                barSize={32}
                isAnimationActive
                animationDuration={850}
              />
              <Bar
                dataKey="MostFollowed"
                fill="#475569"
                radius={[6, 6, 0, 0]}
                barSize={32}
                isAnimationActive
                animationDuration={850}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 tabular-nums">
          {backtestRows.map((row) => (
            <div key={row.budget} className="surface-inset rounded-xl px-4 py-3 flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-[#F8FAFC]">{row.budget} Backtest</span>
              <span className="text-xs font-semibold text-[#10B981]">
                +{row.viewsLift}% views · +{row.engLift}% eng
              </span>
            </div>
          ))}
        </div>

        <div className="pt-2 space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-[#64748B]">
            Honest Failure Cases
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {(evidence.failure_cases || []).map((fc) => (
              <div key={fc.post_id} className="surface-inset rounded-xl px-3.5 py-2.5 text-xs text-[#8E94A8] tabular-nums">
                <strong className="text-[#F8FAFC]">{fc.creator_id}</strong> ({fc.niche}):{" "}
                {formatCount(fc.actual_views)} realized vs {formatCount(fc.predicted_band[0])}–
                {formatCount(fc.predicted_band[2])} band
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
