import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import {
  authLogout,
  authMe,
  biometricRemove,
  createPlan,
  fetchHealth,
  fetchPresets,
  refinePlan,
} from "./api";
import AuthGateView from "./components/AuthGateView";
import CreatorPlanView from "./components/CreatorPlanView";
import EvidenceView from "./components/EvidenceView";
import ExportBriefView from "./components/ExportBriefView";
import FingerprintEnrollModal from "./components/FingerprintEnrollModal";
import GlobalClickEffect from "./components/GlobalClickEffect";
import MayaTour from "./components/MayaTour";
import MayaWidget from "./components/MayaWidget";
import NewBriefView from "./components/NewBriefView";
import OverviewView from "./components/OverviewView";
import ScenarioStudioView from "./components/ScenarioStudioView";
import TopBar from "./components/TopBar";
import TrendsAuditView from "./components/TrendsAuditView";
import {
  getBiometricCache,
  getClickFxPref,
  getStoredToken,
  isTourDone,
  markTourDone,
  resetTourDone,
  setBiometricCache,
  setClickFxPref,
  setStoredToken,
} from "./utils/webauthn";

export default function App() {
  const [authToken, setAuthToken] = useState(() => getStoredToken());
  const [user, setUser] = useState(null);
  const [authChecking, setAuthChecking] = useState(() => Boolean(getStoredToken()));
  const [engineWaking, setEngineWaking] = useState(false);
  const [biometricCache, setBiometricCacheState] = useState(() => getBiometricCache());
  const [showBioPrompt, setShowBioPrompt] = useState(false);

  const [tourOpen, setTourOpen] = useState(false);
  const [clickFxEnabled, setClickFxEnabled] = useState(() => getClickFxPref());

  const [health, setHealth] = useState(null);
  const [presets, setPresets] = useState([]);
  const [planData, setPlanData] = useState(null);
  const [activeView, setActiveView] = useState("new");
  const [lastPrompt, setLastPrompt] = useState("");
  const [cachedApproved, setCachedApproved] = useState(null);

  const [isLoading, setIsLoading] = useState(false);
  const [isRefining, setIsRefining] = useState(false);
  const [errorState, setErrorState] = useState(null);

  // Warm backend on mount (wakes free-tier Render cold starts cleanly in background)
  useEffect(() => {
    let active = true;
    fetchHealth({
      onSlowRequest: (slow) => {
        if (active) setEngineWaking(slow);
      },
      slowDelayMs: 1200,
    })
      .then((res) => {
        if (active) setHealth(res);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setEngineWaking(false);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!authToken) {
      setAuthChecking(false);
      return;
    }
    let active = true;
    authMe(authToken, {
      onSlowRequest: (slow) => {
        if (active) setEngineWaking(slow);
      },
      slowDelayMs: 1200,
    })
      .then((res) => {
        if (!active) return;
        setUser(res.user);
        if (!isTourDone(res.user.email)) {
          setTourOpen(true);
        }
      })
      .catch(() => {
        if (!active) return;
        setStoredToken("");
        setAuthToken("");
        setUser(null);
      })
      .finally(() => {
        if (active) {
          setAuthChecking(false);
          setEngineWaking(false);
        }
      });
    return () => {
      active = false;
    };
  }, [authToken]);

  useEffect(() => {
    if (!user) return;
    fetchHealth().then(setHealth).catch(() => {});
    fetchPresets().then(setPresets).catch(() => {});
  }, [user]);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [activeView]);

  const handleAuthSuccess = (res, { viaBiometric } = {}) => {
    setStoredToken(res.token);
    setAuthToken(res.token);
    setUser(res.user);
    setAuthChecking(false);

    const cache = getBiometricCache();
    const hasDeviceBioForUser = Boolean(
      cache && cache.email?.toLowerCase() === res.user.email.toLowerCase()
    );

    if (!viaBiometric && !hasDeviceBioForUser) {
      setShowBioPrompt(true);
    } else if (!isTourDone(res.user.email)) {
      setTourOpen(true);
    }
  };

  const finishFingerprintStep = (enrolledEntry = null, updatedUser = null) => {
    if (enrolledEntry) {
      setBiometricCache(enrolledEntry);
      setBiometricCacheState(enrolledEntry);
    }
    if (updatedUser) {
      setUser(updatedUser);
    }
    setShowBioPrompt(false);
    if (user && !isTourDone(user.email)) {
      setTourOpen(true);
    }
  };

  const handleRemoveBiometricCache = async () => {
    const cache = getBiometricCache();
    if (authToken && cache?.credentialId) {
      try {
        const res = await biometricRemove(authToken, cache.credentialId);
        setUser(res.user);
      } catch {
        // ignore if already removed
      }
    }
    setBiometricCache(null);
    setBiometricCacheState(null);
  };

  const handleSignOut = async () => {
    const tok = authToken;
    setStoredToken("");
    setAuthToken("");
    setUser(null);
    setShowBioPrompt(false);
    setTourOpen(false);
    setPlanData(null);
    setActiveView("new");
    setErrorState(null);
    if (tok) {
      authLogout(tok).catch(() => {});
    }
  };

  const handleReplayTour = useCallback(() => {
    if (user?.email) {
      resetTourDone(user.email);
    }
    setTourOpen(true);
  }, [user]);

  const handleCloseTour = useCallback(() => {
    if (user?.email) {
      markTourDone(user.email);
    }
    setTourOpen(false);
  }, [user]);

  const handleCreate = async (prompt) => {
    setErrorState(null);
    setIsLoading(true);
    try {
      const res = await createPlan(prompt, null, {
        onSlowRequest: (slow) => setEngineWaking(slow),
        slowDelayMs: 1500,
      });
      setPlanData(res);
      setLastPrompt(prompt);
      setCachedApproved(null);
      setActiveView("overview");
    } catch (err) {
      setErrorState({
        message: err.message || "Unable to create campaign plan.",
        retry: () => handleCreate(prompt),
      });
    } finally {
      setIsLoading(false);
      setEngineWaking(false);
    }
  };

  const handleRefine = async (message) => {
    if (!planData?.session_id) return;
    setErrorState(null);
    setIsRefining(true);
    try {
      const res = await refinePlan(planData.session_id, message, lastPrompt || null);
      setPlanData(res);
      setCachedApproved(null);
    } catch (err) {
      setErrorState({
        message: err.message || "Unable to recalculate campaign plan.",
        retry: () => handleRefine(message),
      });
    } finally {
      setIsRefining(false);
    }
  };

  const handleApprove = () => {
    if (!planData?.session_id) return;
    setErrorState(null);
    setActiveView("export");
  };

  const toggleClickFx = () => {
    const next = !clickFxEnabled;
    setClickFxEnabled(next);
    setClickFxPref(next);
  };

  const hasBiometricForUser = Boolean(
    user &&
      biometricCache &&
      biometricCache.email?.toLowerCase() === user.email.toLowerCase()
  );

  const isBootstrap = planData ? planData.is_bootstrap : Boolean(health?.is_bootstrap);
  const cutoffDate = planData?.cutoff_date || health?.cutoff_date;

  return (
    <>
      <GlobalClickEffect enabled={clickFxEnabled} />

      {authChecking ? (
        <div className="min-h-screen bg-[#090A10] flex flex-col items-center justify-center gap-2 text-sm text-[#8E94A8]">
          <span>{engineWaking ? "Waking analytics engine..." : "Restoring session..."}</span>
        </div>
      ) : !user ? (
        <AuthGateView
          biometricCache={biometricCache}
          onAuthSuccess={handleAuthSuccess}
          onRemoveBiometricCache={handleRemoveBiometricCache}
          engineWaking={engineWaking}
        />
      ) : showBioPrompt ? (
        <FingerprintEnrollModal
          userEmail={user.email}
          token={authToken}
          onEnrolled={(entry, updatedUser) => finishFingerprintStep(entry, updatedUser)}
          onSkip={() => finishFingerprintStep(null, null)}
        />
      ) : (
        <div className="relative min-h-screen bg-[#090A10] text-[#F8FAFC] overflow-x-clip">
          {/* Diffused Midnight Ambient Radial Glows */}
          <div
            aria-hidden="true"
            className="ambient-glow-violet no-print pointer-events-none fixed -top-40 left-[12%] w-[36rem] h-[36rem] rounded-full blur-[140px] z-0"
            style={{
              background: "radial-gradient(circle, rgba(124,58,237,0.18) 0%, transparent 72%)",
            }}
          />
          <div
            aria-hidden="true"
            className="ambient-glow-amber no-print pointer-events-none fixed -bottom-44 right-[8%] w-[32rem] h-[32rem] rounded-full blur-[140px] z-0"
            style={{
              background: "radial-gradient(circle, rgba(251,146,60,0.11) 0%, transparent 72%)",
            }}
          />

          <div className="relative z-10">
            <TopBar
              activeView={activeView}
              onNavigate={(view) => {
                setErrorState(null);
                setActiveView(view);
              }}
              hasPlan={Boolean(planData)}
              isBootstrap={isBootstrap}
              cutoffDate={cutoffDate}
              onApprove={handleApprove}
              isApproving={false}
              userEmail={user.email}
              hasBiometricForUser={hasBiometricForUser}
              onOpenBiometricSetup={() => setShowBioPrompt(true)}
              onRemoveBiometric={handleRemoveBiometricCache}
              onReplayTour={handleReplayTour}
              clickFxEnabled={clickFxEnabled}
              onToggleClickFx={toggleClickFx}
              onSignOut={handleSignOut}
            />

            {engineWaking && !errorState && (
              <div className="max-w-6xl mx-auto px-4 sm:px-6 pt-3">
                <div className="rounded-xl surface-inset px-4 py-2 text-xs text-[#C4B5FD] flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#A78BFA] animate-pulse" />
                  <span>Waking analytics engine...</span>
                </div>
              </div>
            )}

            {errorState && (
              <div className="max-w-6xl mx-auto px-4 sm:px-6 pt-4">
                <div
                  role="alert"
                  className="rounded-xl bg-amber-500/12 border border-amber-500/25 text-amber-300 px-4 py-3 text-xs sm:text-sm flex items-center justify-between gap-3"
                >
                  <span>{errorState.message}</span>
                  <div className="flex items-center gap-2 shrink-0">
                    {errorState.retry && (
                      <button
                        type="button"
                        onClick={errorState.retry}
                        className="btn-gradient-pill inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-medium cursor-pointer"
                      >
                        <RefreshCw className="w-3 h-3" />
                        Retry
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setErrorState(null)}
                      className="text-xs underline cursor-pointer"
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              </div>
            )}

            {activeView === "new" && (
              <NewBriefView presets={presets} onSubmit={handleCreate} isLoading={isLoading} />
            )}

            {activeView !== "new" && (
              <main className="max-w-6xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
                {activeView === "overview" && planData && (
                  <OverviewView
                    planData={planData}
                    onRefine={handleRefine}
                    onNavigate={setActiveView}
                    isBusy={isRefining}
                  />
                )}

                {activeView === "creators" && planData && <CreatorPlanView planData={planData} />}

                {activeView === "scenario" && planData && (
                  <ScenarioStudioView
                    planData={planData}
                    onRefine={handleRefine}
                    isBusy={isRefining}
                  />
                )}

                {activeView === "trends" && (
                  <TrendsAuditView sessionId={planData?.session_id || null} />
                )}

                {activeView === "evidence" && <EvidenceView />}

                {activeView === "export" && planData && (
                  <ExportBriefView
                    planData={planData}
                    cachedApproved={cachedApproved}
                    onApproved={setCachedApproved}
                  />
                )}
              </main>
            )}
          </div>

          <MayaTour
            open={tourOpen}
            onSkip={handleCloseTour}
            onFinish={handleCloseTour}
            onNavigateForStep={(viewId) => setActiveView(viewId)}
          />

          <MayaWidget
            activePage={activeView}
            planData={planData}
            onNavigate={(viewId) => {
              if (
                ["overview", "creators", "scenario", "export"].includes(viewId) &&
                !planData
              ) {
                setActiveView("new");
              } else {
                setActiveView(viewId);
              }
            }}
            onReplayTour={handleReplayTour}
          />
        </div>
      )}
    </>
  );
}
