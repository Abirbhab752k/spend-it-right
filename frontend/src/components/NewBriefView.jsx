import { useState } from "react";
import { ArrowRight } from "lucide-react";
import GlassCoinsGraphic from "./GlassCoinsGraphic";

export default function NewBriefView({ presets, onSubmit, isLoading }) {
  const [prompt, setPrompt] = useState("");

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!prompt.trim() || isLoading) return;
    onSubmit(prompt.trim());
  };

  return (
    <div className="min-h-[calc(100vh-56px)] flex flex-col items-center justify-center px-4 sm:px-6 py-10">
      <div className="w-full max-w-2xl space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center gap-4 sm:gap-6 animate-in">
          <div className="shrink-0 self-start sm:self-center">
            <GlassCoinsGraphic compact />
          </div>
          <h1 className="text-3xl sm:text-4xl font-semibold tracking-tight text-[#F8FAFC] leading-tight">
            Allocate creator spend with{" "}
            <span className="gradient-accent-text">calibrated evidence.</span>
          </h1>
        </div>

        <form
          id="brief-input-card"
          onSubmit={handleSubmit}
          className="surface-card surface-card-interactive rounded-2xl p-3 focus-within:border-violet-400/45 focus-within:ring-2 focus-within:ring-violet-500/20 stagger-1"
        >
          <textarea
            rows={4}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                handleSubmit(e);
              }
            }}
            placeholder="Describe what you're launching and your budget (e.g., Sunscreen for college students, ₹10,00,000)"
            aria-label="Campaign brief prompt"
            className="w-full resize-none bg-transparent px-3 py-2 text-base text-[#F8FAFC] placeholder:text-[#64748B] focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 px-2 pt-2">
            <span className="text-xs text-[#8E94A8]">
              Past-only ML · Simulated CPMs
            </span>
            <button
              type="submit"
              disabled={isLoading || !prompt.trim()}
              className="btn-gradient-pill inline-flex items-center gap-2 rounded-full text-sm font-medium px-5 py-2 whitespace-nowrap shrink-0 cursor-pointer disabled:cursor-not-allowed"
            >
              {isLoading ? "Building..." : "Build Plan"}
              <ArrowRight className="w-4 h-4 shrink-0" />
            </button>
          </div>
        </form>

        <div className="flex flex-wrap gap-2 stagger-2">
          {(presets || []).map((p) => (
            <button
              key={p.id}
              type="button"
              disabled={isLoading}
              onClick={() => {
                setPrompt(p.prompt);
                onSubmit(p.prompt);
              }}
              className="btn-glass rounded-full px-3.5 py-1.5 text-xs font-medium text-[#E2E8F0] tabular-nums cursor-pointer disabled:opacity-50"
            >
              {p.title} · {p.tag.split("·")[0].trim()}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
