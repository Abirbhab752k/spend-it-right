import { useEffect, useState } from "react";
import { Sparkles, X } from "lucide-react";

const TOUR_STEPS = [
  {
    id: "welcome",
    title: "Hi, I'm Maya — quick tour of Spend It Right.",
    body: "Turn a plain-English launch goal and rupee budget into one defensible creator plan backed by past-only ML and deterministic optimization.",
    targetSelector: null,
  },
  {
    id: "menu",
    title: "Navigate across 7 workspaces via ≡",
    body: "Trends & Audit, Model Evidence, and New Brief are always open. Overview, Creator Plan, Scenario Studio, and Export Brief unlock as soon as you generate a plan.",
    targetSelector: "#nav-menu-trigger",
  },
  {
    id: "brief",
    title: "Start from one plain-English prompt",
    body: "Describe what you're launching and your ₹ budget—or tap a starter chip. Zero filter forms or manual spreadsheets.",
    targetSelector: "#brief-input-card",
    preferView: "new",
  },
  {
    id: "evidence",
    title: "Real YouTube intelligence & audit checks",
    body: "Trends & Audit tracks topic momentum and neutral peer anomalies; Model Evidence exposes all 4 held-out validation checks and ₹10L / ₹6L backtests.",
    targetSelector: "#nav-menu-trigger",
  },
  {
    id: "plan_views",
    title: "Overview, Creator Plan & Scenario Studio",
    body: "Once a brief runs, inspect calibrated 80% range bars per creator, click rows for concise rationale tags, and push back in Scenario Studio to see live Before/After diffs.",
    targetSelector: "#nav-menu-trigger",
  },
  {
    id: "export",
    title: "Approve & Export Brief",
    body: "Use Approve Plan in the top bar anytime to open the print-ready brief and copy Markdown or download JSON.",
    targetSelector: "#top-bar-right",
  },
  {
    id: "maya",
    title: "Ask Maya anytime by chat or voice",
    body: "Tap Maya in the bottom-right corner for quick answers, direct page links, or hands-free voice replies in Female or Male voice.",
    targetSelector: "#maya-launcher-btn",
  },
];

export default function MayaTour({
  open,
  onSkip,
  onFinish,
  onNavigateForStep,
}) {
  const [stepIdx, setStepIdx] = useState(0);
  const [rect, setRect] = useState(null);
  const [viewport, setViewport] = useState(() => ({
    w: typeof window !== "undefined" ? window.innerWidth : 1280,
    h: typeof window !== "undefined" ? window.innerHeight : 800,
  }));

  const step = TOUR_STEPS[stepIdx] || TOUR_STEPS[0];

  useEffect(() => {
    if (!open) {
      setStepIdx(0);
      return;
    }
    if (step.preferView && onNavigateForStep) {
      onNavigateForStep(step.preferView);
    }
  }, [open, stepIdx, step.preferView, onNavigateForStep]);

  useEffect(() => {
    if (!open) return undefined;

    const measure = () => {
      setViewport({ w: window.innerWidth, h: window.innerHeight });
      if (!step.targetSelector) {
        setRect(null);
        return;
      }
      const el = document.querySelector(step.targetSelector);
      if (!el) {
        setRect(null);
        return;
      }
      const r = el.getBoundingClientRect();
      setRect({
        top: Math.max(4, r.top - 6),
        left: Math.max(4, r.left - 6),
        width: r.width + 12,
        height: r.height + 12,
      });
    };

    const timer = window.setTimeout(measure, 40);
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [open, step.targetSelector, stepIdx]);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") onSkip();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onSkip]);

  if (!open) return null;

  const cardWidth = Math.min(340, viewport.w - 24);
  const approxCardHeight = 220;

  let cardStyle = {};
  if (!rect) {
    const centeredLeft = Math.max(12, Math.round((viewport.w - cardWidth) / 2));
    const centeredTop = Math.max(16, Math.round((viewport.h - approxCardHeight) / 2));
    cardStyle = {
      top: `${centeredTop}px`,
      left: `${centeredLeft}px`,
      width: `${cardWidth}px`,
    };
  } else {
    const spaceBelow = viewport.h - (rect.top + rect.height);
    const placeBelow = spaceBelow >= approxCardHeight + 18 || rect.top < 200;
    const rawTop = placeBelow ? rect.top + rect.height + 12 : rect.top - approxCardHeight - 12;
    const clampedTop = Math.max(12, Math.min(viewport.h - approxCardHeight - 12, rawTop));
    const rawLeft = rect.left;
    const clampedLeft = Math.max(12, Math.min(viewport.w - cardWidth - 12, rawLeft));
    cardStyle = {
      top: `${clampedTop}px`,
      left: `${clampedLeft}px`,
      width: `${cardWidth}px`,
    };
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Maya guided tour"
      className="fixed inset-0 z-[90]"
    >
      {/* Frosted Dark-Glass Overlay or Spotlight Cutout */}
      {!rect ? (
        <div
          className="fixed inset-0 bg-[#05060B]/70 backdrop-blur-[2px]"
          onClick={onSkip}
        />
      ) : (
        <>
          <div className="fixed inset-0 bg-transparent" onClick={onSkip} />
          <div
            aria-hidden="true"
            className="fixed rounded-xl pointer-events-none transition-all duration-200 ring-1 ring-violet-400/70"
            style={{
              top: `${rect.top}px`,
              left: `${rect.left}px`,
              width: `${rect.width}px`,
              height: `${rect.height}px`,
              boxShadow: "0 0 0 9999px rgba(5, 6, 11, 0.72), 0 0 28px rgba(139, 92, 246, 0.35)",
            }}
          />
        </>
      )}

      {/* Calm Dark-Glass Tour Card */}
      <div
        style={cardStyle}
        className="fixed z-[95] surface-card bg-[#121522]/94 rounded-2xl border border-white/12 p-5 space-y-4 animate-in"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#F8FAFC]">
            <Sparkles className="w-3.5 h-3.5 text-[#A78BFA]" />
            Maya · {stepIdx + 1} / {TOUR_STEPS.length}
          </div>
          <button
            type="button"
            onClick={onSkip}
            className="inline-flex items-center gap-1 text-xs font-medium text-[#8E94A8] hover:text-[#F8FAFC] cursor-pointer"
          >
            Skip tour
            <X className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="space-y-1.5">
          <h3 className="text-sm sm:text-base font-semibold tracking-tight text-[#F8FAFC]">
            {step.title}
          </h3>
          <p className="text-xs sm:text-sm text-[#8E94A8] leading-relaxed">{step.body}</p>
        </div>

        <div className="flex items-center justify-between gap-2 pt-1">
          <button
            type="button"
            disabled={stepIdx === 0}
            onClick={() => setStepIdx((i) => Math.max(0, i - 1))}
            className="btn-glass rounded-full disabled:opacity-40 text-xs font-medium px-3.5 py-1.5 cursor-pointer disabled:cursor-not-allowed"
          >
            Back
          </button>

          {stepIdx < TOUR_STEPS.length - 1 ? (
            <button
              type="button"
              onClick={() => setStepIdx((i) => Math.min(TOUR_STEPS.length - 1, i + 1))}
              className="btn-gradient-pill rounded-full text-xs font-medium px-4 py-1.5 cursor-pointer"
            >
              Next
            </button>
          ) : (
            <button
              type="button"
              onClick={onFinish}
              className="btn-gradient-pill rounded-full text-xs font-medium px-4 py-1.5 cursor-pointer"
            >
              Finish
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
