import { useEffect, useState } from "react";

function isDarkSurface(target) {
  let el = target instanceof Element ? target : null;
  while (el && el !== document.documentElement) {
    const bg = window.getComputedStyle(el).backgroundColor;
    if (bg && bg !== "transparent" && bg !== "rgba(0, 0, 0, 0)") {
      const m = bg.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
      if (m) {
        const alpha = m[4] !== undefined ? parseFloat(m[4]) : 1;
        if (alpha > 0.25) {
          const r = Number(m[1]);
          const g = Number(m[2]);
          const b = Number(m[3]);
          const lum = 0.299 * r + 0.587 * g + 0.114 * b;
          return lum < 145;
        }
      }
    }
    el = el.parentElement;
  }
  return true;
}

export default function GlobalClickEffect({ enabled = true }) {
  const [ripples, setRipples] = useState([]);

  useEffect(() => {
    if (!enabled) return undefined;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) {
      return undefined;
    }

    const handlePointerDown = (e) => {
      if (e.button !== undefined && e.button !== 0 && e.pointerType === "mouse") {
        return;
      }
      const id = `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
      const dark = isDarkSurface(e.target);
      const entry = {
        id,
        x: e.clientX,
        y: e.clientY,
        dark,
      };
      setRipples((prev) => [...prev.slice(-7), entry]);
      window.setTimeout(() => {
        setRipples((prev) => prev.filter((r) => r.id !== id));
      }, 460);
    };

    window.addEventListener("pointerdown", handlePointerDown, { capture: true, passive: true });
    return () => window.removeEventListener("pointerdown", handlePointerDown, { capture: true });
  }, [enabled]);

  if (!enabled || ripples.length === 0) return null;

  return (
    <div
      aria-hidden="true"
      className="fixed inset-0 pointer-events-none z-[9999] overflow-hidden"
    >
      {ripples.map((r) => (
        <span
          key={r.id}
          className="click-ripple-ring"
          style={{
            left: `${r.x}px`,
            top: `${r.y}px`,
            borderColor: r.dark ? "rgba(255, 255, 255, 0.40)" : "rgba(17, 17, 16, 0.28)",
            backgroundColor: r.dark ? "rgba(168, 85, 247, 0.14)" : "rgba(17, 17, 16, 0.04)",
            boxShadow: r.dark ? "0 0 14px rgba(168, 85, 247, 0.42)" : "none",
          }}
        />
      ))}
    </div>
  );
}
