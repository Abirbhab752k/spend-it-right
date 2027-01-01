import { useEffect, useRef, useState } from "react";
import {
  Activity,
  BarChart2,
  Check,
  Compass,
  FileText,
  Fingerprint,
  GitCompareArrows,
  LayoutGrid,
  LogOut,
  Menu,
  Plus,
  Sparkles,
  User,
  Users,
} from "lucide-react";
import { maskEmail } from "../utils/webauthn";

export const NAV_ITEMS = [
  { id: "overview", label: "Overview", icon: LayoutGrid, requiresPlan: true, emptyHint: "Create a plan" },
  { id: "creators", label: "Creator Plan", icon: Users, requiresPlan: true, emptyHint: "Create a plan" },
  { id: "scenario", label: "Scenario Studio", icon: GitCompareArrows, requiresPlan: true, emptyHint: "Create a plan" },
  { id: "trends", label: "Trends & Audit", icon: Activity, requiresPlan: false },
  { id: "evidence", label: "Model Evidence", icon: BarChart2, requiresPlan: false },
  { id: "export", label: "Export Brief", icon: FileText, requiresPlan: true, emptyHint: "Approve plan" },
  { id: "new", label: "New Brief", icon: Plus, requiresPlan: false },
];

export default function TopBar({
  activeView,
  onNavigate,
  hasPlan,
  isBootstrap,
  cutoffDate,
  onApprove,
  isApproving,
  userEmail,
  hasBiometricForUser,
  onOpenBiometricSetup,
  onRemoveBiometric,
  onReplayTour,
  clickFxEnabled,
  onToggleClickFx,
  onSignOut,
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [demoPopoverOpen, setDemoPopoverOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const menuContainerRef = useRef(null);
  const demoRef = useRef(null);
  const accountRef = useRef(null);
  const menuItemRefs = useRef([]);

  const activeItem = NAV_ITEMS.find((i) => i.id === activeView) || NAV_ITEMS[0];

  useEffect(() => {
    const handlePointerDown = (e) => {
      if (menuContainerRef.current && !menuContainerRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
      if (demoRef.current && !demoRef.current.contains(e.target)) {
        setDemoPopoverOpen(false);
      }
      if (accountRef.current && !accountRef.current.contains(e.target)) {
        setAccountOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if (e.key === "Escape") {
        setMenuOpen(false);
        setDemoPopoverOpen(false);
        setAccountOpen(false);
      }
    };
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  useEffect(() => {
    if (menuOpen) {
      const idx = NAV_ITEMS.findIndex((i) => i.id === activeView);
      const target = menuItemRefs.current[idx >= 0 ? idx : 0];
      target?.focus();
    }
  }, [menuOpen, activeView]);

  const handleMenuKeyDown = (e) => {
    const enabledIndices = NAV_ITEMS.map((item, idx) =>
      !item.requiresPlan || hasPlan ? idx : -1
    ).filter((idx) => idx !== -1);
    enabledIndices.push(NAV_ITEMS.length);
    if (!enabledIndices.length) return;

    const currentIdx = menuItemRefs.current.findIndex((el) => el === document.activeElement);
    const pos = enabledIndices.indexOf(currentIdx);

    if (e.key === "ArrowDown") {
      e.preventDefault();
      const next = enabledIndices[(pos + 1) % enabledIndices.length];
      menuItemRefs.current[next]?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      const prev = enabledIndices[(pos - 1 + enabledIndices.length) % enabledIndices.length];
      menuItemRefs.current[prev]?.focus();
    } else if (e.key === "Home") {
      e.preventDefault();
      menuItemRefs.current[enabledIndices[0]]?.focus();
    } else if (e.key === "End") {
      e.preventDefault();
      menuItemRefs.current[enabledIndices[enabledIndices.length - 1]]?.focus();
    }
  };

  return (
    <header className="sticky top-0 z-40 h-14 bg-[#090A10]/80 backdrop-blur-xl border-b border-white/[0.07]">
      <div className="max-w-6xl mx-auto h-full px-3 sm:px-6 flex items-center justify-between gap-2 sm:gap-4">
        {/* Left: Hamburger + Wordmark + Active Page */}
        <div className="flex items-center gap-2 sm:gap-3 min-w-0" ref={menuContainerRef}>
          <div className="relative shrink-0">
            <button
              id="nav-menu-trigger"
              type="button"
              onClick={() => setMenuOpen((o) => !o)}
              aria-expanded={menuOpen}
              aria-haspopup="menu"
              aria-controls="main-nav-menu"
              aria-label="Open navigation menu"
              className="inline-flex items-center justify-center w-9 h-9 rounded-lg text-[#F8FAFC] hover:bg-white/[0.08] transition-colors cursor-pointer"
            >
              <Menu className="w-5 h-5" />
            </button>

            {menuOpen && (
              <div
                id="main-nav-menu"
                role="menu"
                onKeyDown={handleMenuKeyDown}
                className="animate-menu absolute left-0 mt-2 w-72 rounded-xl bg-[#121521]/95 backdrop-blur-2xl shadow-2xl border border-white/10 p-1.5 z-50"
              >
                {NAV_ITEMS.map((item, idx) => {
                  const Icon = item.icon;
                  const disabled = item.requiresPlan && !hasPlan;
                  const isActive = item.id === activeView;
                  const tooltip = disabled
                    ? item.emptyHint === "Approve plan"
                      ? "Create and approve a campaign plan first"
                      : "Create a campaign plan in New Brief first"
                    : undefined;
                  return (
                    <button
                      key={item.id}
                      ref={(el) => {
                        menuItemRefs.current[idx] = el;
                      }}
                      type="button"
                      role="menuitem"
                      disabled={disabled}
                      title={tooltip}
                      onClick={() => {
                        if (disabled) return;
                        onNavigate(item.id);
                        setMenuOpen(false);
                      }}
                      className={`w-full flex items-center justify-between gap-2.5 px-3 py-2 rounded-lg text-sm transition-colors ${
                        disabled
                          ? "text-[#475569] cursor-not-allowed"
                          : isActive
                          ? "bg-violet-500/18 text-[#F8FAFC] font-medium border border-violet-400/25 cursor-pointer"
                          : "text-[#94A3B8] hover:bg-white/[0.06] hover:text-[#F8FAFC] cursor-pointer"
                      }`}
                    >
                      <span className="flex items-center gap-2.5 whitespace-nowrap">
                        <Icon className={`w-4 h-4 shrink-0 ${isActive ? "text-[#C4B5FD]" : ""}`} />
                        <span>{item.label}</span>
                      </span>
                      {disabled && item.emptyHint ? (
                        <span className="text-[11px] font-normal text-[#64748B] whitespace-nowrap">
                          {item.emptyHint}
                        </span>
                      ) : (
                        isActive && <Check className="w-3.5 h-3.5 text-[#C4B5FD] shrink-0" />
                      )}
                    </button>
                  );
                })}

                <div className="mt-1.5 pt-1.5 border-t border-white/[0.07]">
                  <button
                    ref={(el) => {
                      menuItemRefs.current[NAV_ITEMS.length] = el;
                    }}
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setMenuOpen(false);
                      onReplayTour();
                    }}
                    className="w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm text-[#94A3B8] hover:bg-white/[0.06] hover:text-[#F8FAFC] transition-colors cursor-pointer"
                  >
                    <Compass className="w-4 h-4 shrink-0 text-[#FB923C]" />
                    <span>Replay Maya Tour</span>
                  </button>
                </div>
              </div>
            )}
          </div>

          <button
            type="button"
            onClick={() => onNavigate(hasPlan ? "overview" : "new")}
            className="text-sm font-semibold tracking-tight text-[#F8FAFC] whitespace-nowrap cursor-pointer"
          >
            Spend It Right
          </button>

          <span className="hidden sm:inline text-white/20 select-none" aria-hidden="true">
            /
          </span>

          <span className="hidden sm:inline text-sm text-[#8E94A8] font-medium whitespace-nowrap truncate">
            {activeItem.label}
          </span>
        </div>

        {/* Right: Demo pill (bootstrap only) + Simulated fees + Approve Plan + Account */}
        <div id="top-bar-right" className="flex items-center gap-2 sm:gap-2.5 shrink-0">
          {isBootstrap && (
            <div className="relative" ref={demoRef}>
              <button
                type="button"
                onClick={() => setDemoPopoverOpen((v) => !v)}
                aria-expanded={demoPopoverOpen}
                className="inline-flex items-center gap-1.5 rounded-full bg-amber-500/12 border border-amber-500/25 text-amber-300 px-2.5 py-1 text-xs font-medium whitespace-nowrap hover:bg-amber-500/20 transition-colors cursor-pointer"
              >
                <span className="w-1.5 h-1.5 rounded-full bg-[#F59E0B] shrink-0" />
                <span>Demo data</span>
              </button>

              {demoPopoverOpen && (
                <div className="animate-menu absolute right-0 mt-2 w-72 rounded-xl bg-[#121521]/95 backdrop-blur-2xl shadow-2xl border border-white/10 p-3.5 text-xs text-[#8E94A8] z-50">
                  <p className="font-medium text-[#F8FAFC] mb-1">Bootstrap fixture active</p>
                  <p className="leading-relaxed">
                    Swap in real public YouTube or Kaggle posts before submitting metrics.
                    {cutoffDate ? ` Cutoff: ${cutoffDate.slice(0, 10)}.` : ""}
                  </p>
                </div>
              )}
            </div>
          )}

          <span
            title="Fees are estimated from pre-cutoff median views × niche CPM tier"
            className="hidden md:inline text-xs text-[#64748B] whitespace-nowrap"
          >
            Simulated fees
          </span>

          {hasPlan && activeView !== "export" && (
            <button
              type="button"
              onClick={onApprove}
              disabled={isApproving}
              className="btn-gradient-pill rounded-full text-xs sm:text-sm font-medium px-3.5 sm:px-4 py-1.5 whitespace-nowrap cursor-pointer disabled:opacity-50"
            >
              {isApproving ? "Approving..." : "Approve Plan"}
            </button>
          )}

          {userEmail && (
            <div className="relative" ref={accountRef}>
              <button
                type="button"
                onClick={() => setAccountOpen((v) => !v)}
                aria-expanded={accountOpen}
                aria-haspopup="menu"
                aria-label="Account settings"
                className="btn-glass inline-flex items-center gap-1.5 rounded-full px-2.5 py-1.5 text-xs font-medium text-[#F8FAFC] whitespace-nowrap cursor-pointer"
              >
                <User className="w-3.5 h-3.5 shrink-0 text-[#C4B5FD]" />
                <span className="hidden sm:inline max-w-[120px] truncate tabular-nums">
                  {maskEmail(userEmail)}
                </span>
              </button>

              {accountOpen && (
                <div
                  role="menu"
                  className="animate-menu absolute right-0 mt-2 w-64 rounded-xl bg-[#121521]/95 backdrop-blur-2xl shadow-2xl border border-white/10 p-2 z-50 space-y-1 text-xs"
                >
                  <div className="px-2.5 py-2 rounded-lg surface-inset">
                    <div className="text-[10px] uppercase tracking-wider text-[#64748B]">
                      Signed in
                    </div>
                    <div className="font-medium text-[#F8FAFC] truncate mt-0.5">{userEmail}</div>
                  </div>

                  <button
                    type="button"
                    role="menuitem"
                    onClick={onToggleClickFx}
                    className="w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-[#8E94A8] hover:bg-white/[0.06] hover:text-[#F8FAFC] cursor-pointer"
                  >
                    <span className="inline-flex items-center gap-2">
                      <Sparkles className="w-3.5 h-3.5 text-[#A78BFA]" />
                      Click effects
                    </span>
                    <span
                      className={`font-medium ${
                        clickFxEnabled ? "text-[#10B981]" : "text-[#64748B]"
                      }`}
                    >
                      {clickFxEnabled ? "On" : "Off"}
                    </span>
                  </button>

                  {hasBiometricForUser ? (
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setAccountOpen(false);
                        onRemoveBiometric();
                      }}
                      className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-[#8E94A8] hover:bg-white/[0.06] hover:text-[#F59E0B] cursor-pointer"
                    >
                      <Fingerprint className="w-3.5 h-3.5" />
                      Remove saved fingerprint
                    </button>
                  ) : (
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setAccountOpen(false);
                        onOpenBiometricSetup();
                      }}
                      className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-[#8E94A8] hover:bg-white/[0.06] hover:text-[#F8FAFC] cursor-pointer"
                    >
                      <Fingerprint className="w-3.5 h-3.5" />
                      Enable fingerprint sign-in
                    </button>
                  )}

                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setAccountOpen(false);
                      onReplayTour();
                    }}
                    className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-[#8E94A8] hover:bg-white/[0.06] hover:text-[#F8FAFC] cursor-pointer"
                  >
                    <Compass className="w-3.5 h-3.5" />
                    Replay Maya Tour
                  </button>

                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      setAccountOpen(false);
                      onSignOut();
                    }}
                    className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-[#F8FAFC] font-medium hover:bg-white/[0.08] cursor-pointer"
                  >
                    <LogOut className="w-3.5 h-3.5 text-[#FB923C]" />
                    Sign out
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
