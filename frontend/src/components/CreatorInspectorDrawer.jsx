import { useEffect, useState } from "react";
import { AlertCircle, X } from "lucide-react";
import { fetchCreatorDiagnostic } from "../api";
import { formatCount, formatINR, humanizeLabel } from "../utils/format";

export default function CreatorInspectorDrawer({ item, sessionId, onClose }) {
  const [diag, setDiag] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!item) return;
    let active = true;
    setDiag(null);
    setLoading(true);
    fetchCreatorDiagnostic(item.creator_id, sessionId)
      .then((res) => {
        if (active) setDiag(res);
      })
      .catch(() => {
        if (active) setDiag(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [item, sessionId]);

  useEffect(() => {
    if (!item) return;
    const onKey = (e) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [item, onClose]);

  if (!item) return null;

  const postLabel = item.posts === 1 ? "post" : "posts";

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#05060B]/70 backdrop-blur-[2px]"
      onClick={onClose}
    >
      <aside
        role="dialog"
        aria-label={`${item.creator_id} details`}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md bg-[#0E111B]/95 backdrop-blur-2xl border-l border-white/10 h-full overflow-y-auto shadow-2xl p-6 space-y-5 animate-in"
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-semibold tracking-tight text-[#F8FAFC]">
                {item.creator_id}
              </h2>
              <span className="surface-inset rounded-full text-[#8E94A8] px-2.5 py-0.5 text-xs font-medium">
                {humanizeLabel(item.primary_niche)} · {humanizeLabel(item.primary_format)}
              </span>
            </div>
            <div className="mt-1 text-sm font-medium text-[#F8FAFC] tabular-nums">
              {formatINR(item.total_cost_inr)}{" "}
              <span className="text-[#8E94A8] font-normal">
                ({item.posts} {postLabel} × {formatINR(item.simulated_fee_per_post_inr)} sim.)
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close creator inspector"
            className="rounded-lg p-1.5 text-[#8E94A8] hover:text-[#F8FAFC] hover:bg-white/[0.08] cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Concise Scannable Tags */}
        <div className="surface-card rounded-2xl p-4 space-y-3">
          <div className="flex items-start justify-between gap-3">
            <span className="text-xs font-medium text-[#64748B] w-24 shrink-0">Rationale</span>
            <span className="text-xs sm:text-sm text-[#F8FAFC] text-right tabular-nums">
              {item.rationale_short || `${item.brand_fit_pct}% fit · ${item.trend_label} ${item.trend_growth_pct}%`}
            </span>
          </div>

          <div className="flex items-start justify-between gap-3">
            <span className="text-xs font-medium text-[#64748B] w-24 shrink-0">Trade-off</span>
            <span className="text-xs sm:text-sm text-[#F8FAFC] text-right tabular-nums">
              {item.tradeoff_short || "Outranked lower-efficiency alternatives"}
            </span>
          </div>

          <div className="flex items-start justify-between gap-3">
            <span className="text-xs font-medium text-[#64748B] w-24 shrink-0">Key Risk</span>
            <span className="text-xs sm:text-sm text-[#8E94A8] text-right tabular-nums">
              {item.risk_short || `${formatCount(item.per_post_pred_views_low)}–${formatCount(item.per_post_pred_views_high)} band`}
            </span>
          </div>

          <div className="flex items-start justify-between gap-3">
            <span className="text-xs font-medium text-[#64748B] w-24 shrink-0">Audit Check</span>
            <span
              className={`text-xs sm:text-sm text-right font-medium ${
                item.audit_status === "clear" ? "text-[#10B981]" : "text-[#F59E0B]"
              }`}
            >
              {item.audit_short || (item.audit_status === "clear" ? "Clear" : "Signal to verify")}
            </span>
          </div>
        </div>

        {item.agent_conflict && (
          <div className="rounded-xl bg-amber-500/12 border border-amber-500/25 px-4 py-3 text-xs text-amber-300 flex items-start gap-2">
            <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold">{item.agent_conflict.title}: </span>
              <span>{item.agent_conflict.explanation}</span>
            </div>
          </div>
        )}

        {/* Pre-Cutoff Samples */}
        <div className="surface-card rounded-2xl p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[#8E94A8]">
              Pre-cutoff Samples
            </h3>
            <span className="text-xs text-[#64748B] tabular-nums">
              {item.prior_total_posts} total uploads
            </span>
          </div>

          {loading && <div className="text-xs text-[#8E94A8]">Loading pre-cutoff posts...</div>}

          {!loading && diag?.recent_posts_sample?.length > 0 && (
            <div className="space-y-2">
              {diag.recent_posts_sample.map((p) => (
                <div
                  key={p.post_id}
                  className="surface-inset rounded-xl px-3 py-2 flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-medium text-[#F8FAFC] truncate">{p.title}</div>
                    <div className="text-[11px] text-[#8E94A8] tabular-nums">
                      {p.published_at.slice(0, 10)} · {humanizeLabel(p.format)}
                    </div>
                  </div>
                  <div className="text-right shrink-0 tabular-nums">
                    <div className="text-xs font-semibold text-[#F8FAFC]">
                      {formatCount(p.views)}
                    </div>
                    <div className="text-[11px] text-[#8E94A8]">
                      {formatCount(p.likes + p.comments)} eng
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
