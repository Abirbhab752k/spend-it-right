import { useEffect, useState } from "react";
import { Check, Copy, Download, Printer } from "lucide-react";
import { approvePlan } from "../api";
import { formatCount, formatINR, humanizeLabel } from "../utils/format";

export default function ExportBriefView({ planData, cachedApproved, onApproved }) {
  const [approved, setApproved] = useState(cachedApproved);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!planData?.session_id) return;
    let active = true;
    setLoading(true);
    setError("");
    approvePlan(planData.session_id)
      .then((res) => {
        if (!active) return;
        setApproved(res);
        onApproved?.(res);
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [planData?.session_id, planData?.plan?.total_allocated_inr, planData?.plan?.budget_inr]);

  const handleCopy = async () => {
    if (!approved?.markdown_brief) return;
    await navigator.clipboard.writeText(approved.markdown_brief);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const downloadFile = (content, filename, mimeType) => {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const { plan, parsed_goal, is_bootstrap, cutoff_date } = planData;

  return (
    <div className="space-y-5 animate-in">
      {/* Export Toolbar */}
      <div className="no-print flex flex-wrap items-center justify-between gap-3">
        <div className="text-sm font-semibold text-[#F8FAFC]">Approved Campaign Brief</div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!approved}
            onClick={handleCopy}
            className="btn-glass inline-flex items-center gap-1.5 rounded-full text-xs font-medium px-3.5 py-2 cursor-pointer disabled:opacity-50"
          >
            {copied ? <Check className="w-3.5 h-3.5 text-[#10B981]" /> : <Copy className="w-3.5 h-3.5" />}
            {copied ? "Copied" : "Copy Markdown"}
          </button>
          <button
            type="button"
            disabled={!approved}
            onClick={() =>
              downloadFile(approved.markdown_brief, "spend-it-right-brief.md", "text/markdown")
            }
            className="btn-glass inline-flex items-center gap-1.5 rounded-full text-xs font-medium px-3.5 py-2 cursor-pointer disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5" />
            Download .md
          </button>
          <button
            type="button"
            disabled={!approved}
            onClick={() =>
              downloadFile(
                JSON.stringify(approved.json_brief, null, 2),
                "spend-it-right-brief.json",
                "application/json"
              )
            }
            className="btn-gradient-pill inline-flex items-center gap-1.5 rounded-full text-xs font-medium px-4 py-2 cursor-pointer disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5" />
            Download JSON
          </button>
          <button
            type="button"
            onClick={() => window.print()}
            className="btn-glass inline-flex items-center gap-1.5 rounded-full text-[#8E94A8] text-xs font-medium px-3.5 py-2 cursor-pointer"
          >
            <Printer className="w-3.5 h-3.5" />
            Print
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl bg-amber-500/12 border border-amber-500/25 text-amber-300 px-4 py-3 text-xs">
          {error}
        </div>
      )}

      {/* Print-Ready Brief Sheet */}
      <article className="surface-card rounded-2xl p-6 sm:p-8 space-y-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold tracking-tight text-[#F8FAFC]">
              {parsed_goal.product} — Creator Campaign Brief
            </h1>
            <p className="text-xs text-[#8E94A8] mt-1">
              Audience: {parsed_goal.target_audience} · Risk: {humanizeLabel(plan.risk_mode)} · Focus:{" "}
              {humanizeLabel(plan.objective)} · Cutoff: {cutoff_date?.slice(0, 10)}
            </p>
          </div>
          <div className="text-right text-xs text-[#64748B]">
            {loading ? "Finalizing..." : approved ? `Approved ${approved.approved_at.slice(0, 10)}` : ""}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 tabular-nums">
          <div className="surface-inset rounded-xl p-4">
            <div className="text-xs text-[#8E94A8]">Allocated Budget (Simulated)</div>
            <div className="text-lg font-semibold text-[#F8FAFC] mt-0.5">
              {formatINR(plan.total_allocated_inr)} / {formatINR(plan.budget_inr)}
            </div>
          </div>
          <div className="surface-inset rounded-xl p-4">
            <div className="text-xs text-[#8E94A8]">Expected Views (80% Range)</div>
            <div className="text-lg font-semibold text-[#F8FAFC] mt-0.5">
              {formatCount(plan.total_pred_views_median)}
            </div>
            <div className="text-[11px] text-[#8E94A8]">
              {formatCount(plan.total_pred_views_low)} – {formatCount(plan.total_pred_views_high)}
            </div>
          </div>
          <div className="surface-inset rounded-xl p-4">
            <div className="text-xs text-[#8E94A8]">Expected Engagement</div>
            <div className="text-lg font-semibold text-[#F8FAFC] mt-0.5">
              {formatCount(plan.total_pred_eng_median)}
            </div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse tabular-nums text-sm">
            <thead>
              <tr className="text-[11px] uppercase tracking-wider text-[#8E94A8] bg-white/[0.03] border-b border-white/[0.06]">
                <th className="py-2.5 px-4 font-medium">Creator</th>
                <th className="py-2.5 px-3 font-medium">Niche</th>
                <th className="py-2.5 px-3 font-medium text-right">Posts</th>
                <th className="py-2.5 px-3 font-medium text-right">Fee (Sim.)</th>
                <th className="py-2.5 px-3 font-medium text-right">Total</th>
                <th className="py-2.5 px-4 font-medium text-right">80% Views Range</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06]">
              {plan.selected_creators.map((s) => (
                <tr key={s.creator_id}>
                  <td className="py-3 px-4">
                    <div className="font-medium text-[#F8FAFC]">{s.creator_id}</div>
                    <div className="text-xs text-[#8E94A8]">{s.rationale_short}</div>
                  </td>
                  <td className="py-3 px-3 text-xs text-[#8E94A8]">
                    {humanizeLabel(s.primary_niche)}
                  </td>
                  <td className="py-3 px-3 text-right text-[#F8FAFC]">{s.posts}</td>
                  <td className="py-3 px-3 text-right text-[#F8FAFC]">
                    {formatINR(s.simulated_fee_per_post_inr)}
                  </td>
                  <td className="py-3 px-3 text-right font-semibold text-[#F8FAFC]">
                    {formatINR(s.total_cost_inr)}
                  </td>
                  <td className="py-3 px-4 text-right text-xs text-[#8E94A8]">
                    {formatCount(s.total_pred_views_low)} – {formatCount(s.total_pred_views_high)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="text-[11px] text-[#64748B]">
          Fees are simulated estimates derived from pre-cutoff median views × niche CPM tier.
          {is_bootstrap ? " Running on bootstrap fixture data." : ""}
        </div>
      </article>
    </div>
  );
}
