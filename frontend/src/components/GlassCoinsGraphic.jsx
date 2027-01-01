export default function GlassCoinsGraphic({ compact = false }) {
  const sizeClass = compact ? "w-28 h-24" : "w-32 h-28";

  return (
    <div
      aria-hidden="true"
      className={`relative mx-auto ${sizeClass} select-none pointer-events-none flex items-center justify-center`}
    >
      {/* Subtle violet/amber ambient disc aura */}
      <div
        className="absolute inset-2 rounded-full blur-2xl opacity-55"
        style={{
          background:
            "radial-gradient(circle at 38% 35%, rgba(139, 92, 246, 0.45), rgba(251, 146, 60, 0.22) 60%, transparent 78%)",
        }}
      />

      <svg
        viewBox="0 0 160 132"
        className="relative w-full h-full overflow-visible drop-shadow-[0_14px_24px_rgba(0,0,0,0.6)]"
      >
        <defs>
          <linearGradient id="glassCoinRimA" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="rgba(255,255,255,0.48)" />
            <stop offset="48%" stopColor="rgba(167,139,250,0.45)" />
            <stop offset="100%" stopColor="rgba(251,146,60,0.48)" />
          </linearGradient>

          <linearGradient id="glassCoinFillDark" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="rgba(124, 58, 237, 0.26)" />
            <stop offset="55%" stopColor="rgba(24, 28, 44, 0.72)" />
            <stop offset="100%" stopColor="rgba(251, 146, 60, 0.18)" />
          </linearGradient>

          <linearGradient id="glassCoinSide" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="rgba(139, 92, 246, 0.35)" />
            <stop offset="50%" stopColor="rgba(255, 255, 255, 0.16)" />
            <stop offset="100%" stopColor="rgba(251, 146, 60, 0.35)" />
          </linearGradient>

          <clipPath id="topCoinClip">
            <ellipse cx="80" cy="48" rx="46" ry="20" />
          </clipPath>
        </defs>

        {/* Bottom Stacked Frosted Coin */}
        <g opacity="0.72">
          <path
            d="M34 84 v10 c0 11 20.6 20 46 20 s46-9 46-20 V84 Z"
            fill="url(#glassCoinSide)"
            stroke="rgba(255,255,255,0.14)"
            strokeWidth="1"
          />
          <ellipse
            cx="80"
            cy="84"
            rx="46"
            ry="20"
            fill="rgba(19, 22, 34, 0.85)"
            stroke="rgba(255,255,255,0.18)"
            strokeWidth="1.1"
          />
        </g>

        {/* Middle Floating Frosted Coin */}
        <g className="coin-float-mid" opacity="0.88">
          <path
            d="M34 66 v9 c0 11 20.6 20 46 20 s46-9 46-20 V66 Z"
            fill="url(#glassCoinSide)"
            stroke="rgba(255,255,255,0.2)"
            strokeWidth="1"
          />
          <ellipse
            cx="80"
            cy="66"
            rx="46"
            ry="20"
            fill="rgba(24, 28, 42, 0.82)"
            stroke="url(#glassCoinRimA)"
            strokeWidth="1.2"
          />
        </g>

        {/* Top Signature Glass Coin with Light-Sheen Sweep */}
        <g className="coin-float-top">
          <path
            d="M34 48 v9 c0 11 20.6 20 46 20 s46-9 46-20 V48 Z"
            fill="url(#glassCoinSide)"
            stroke="rgba(255,255,255,0.26)"
            strokeWidth="1.1"
          />
          <ellipse
            cx="80"
            cy="48"
            rx="46"
            ry="20"
            fill="url(#glassCoinFillDark)"
            stroke="url(#glassCoinRimA)"
            strokeWidth="1.5"
          />
          {/* Inner metallic ring */}
          <ellipse
            cx="80"
            cy="48"
            rx="36"
            ry="14.5"
            fill="none"
            stroke="rgba(255,255,255,0.18)"
            strokeWidth="0.9"
          />
          {/* Top specular arc highlight */}
          <path
            d="M46 42 C56 33, 104 33, 114 42"
            fill="none"
            stroke="rgba(255,255,255,0.48)"
            strokeWidth="1.3"
            strokeLinecap="round"
          />
          {/* Subtle animated sheen sweep clipped inside top disc */}
          <g clipPath="url(#topCoinClip)">
            <rect
              className="coin-sheen"
              x="25"
              y="24"
              width="34"
              height="52"
              fill="rgba(255,255,255,0.26)"
            />
          </g>
          {/* Crisp Rupee center mark */}
          <text
            x="80"
            y="53"
            textAnchor="middle"
            fill="rgba(248, 250, 252, 0.85)"
            fontSize="14"
            fontWeight="600"
            style={{ letterSpacing: "0.02em" }}
          >
            ₹
          </text>
        </g>
      </svg>
    </div>
  );
}
