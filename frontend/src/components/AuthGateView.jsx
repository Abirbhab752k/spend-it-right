import { useEffect, useRef, useState } from "react";
import { Check, Eye, EyeOff, Fingerprint, ShieldCheck } from "lucide-react";
import { authLogin, authSignup, biometricLogin } from "../api";
import { getPasswordChecklist, validateEmailStrict, validatePasswordStrict } from "../utils/validation";
import {
  hasWebAuthnApi,
  isPlatformBiometricSupported,
  maskEmail,
  verifyPlatformPasskey,
} from "../utils/webauthn";
import GlassCoinsGraphic from "./GlassCoinsGraphic";

export default function AuthGateView({
  biometricCache,
  onAuthSuccess,
  onRemoveBiometricCache,
  engineWaking = false,
}) {
  const [mode, setMode] = useState("signin"); // "signin" | "signup"
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [emailTouched, setEmailTouched] = useState(false);
  const [passwordTouched, setPasswordTouched] = useState(false);
  const [showPasswordForm, setShowPasswordForm] = useState(!biometricCache);
  const [serverError, setServerError] = useState("");
  const [bioStatus, setBioStatus] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [slowSubmit, setSlowSubmit] = useState(false);
  const [isBioChecking, setIsBioChecking] = useState(false);
  const autoAttemptedRef = useRef(false);

  const emailCheck = validateEmailStrict(email);
  const pwCheck = validatePasswordStrict(password);
  const checklist = getPasswordChecklist(password);

  const switchMode = (nextMode) => {
    setMode(nextMode);
    setServerError("");
    setBioStatus("");
    if (nextMode === "signup") {
      setShowPasswordForm(true);
    } else if (biometricCache) {
      setShowPasswordForm(false);
    }
  };

  const triggerFingerprintSignIn = async (silentAuto = false) => {
    if (!biometricCache || isBioChecking) return;
    setServerError("");
    if (!hasWebAuthnApi()) {
      if (!silentAuto) {
        setBioStatus(
          "This browser window doesn't expose Touch ID/Windows Hello. Open in Chrome or Safari on localhost/HTTPS, or sign in with your password."
        );
      }
      return;
    }
    if (!silentAuto) setBioStatus("Waiting for device verification...");
    setIsBioChecking(true);
    try {
      const assertion = await verifyPlatformPasskey(biometricCache.credentialId);
      const res = await biometricLogin(biometricCache.email, assertion);
      onAuthSuccess(res, { viaBiometric: true });
    } catch (err) {
      if (silentAuto) {
        setBioStatus("");
      } else {
        setBioStatus(
          err?.message ||
            "Fingerprint verification did not complete. Tap again or use your password."
        );
      }
    } finally {
      setIsBioChecking(false);
    }
  };

  useEffect(() => {
    if (autoAttemptedRef.current) return;
    if (mode !== "signin" || !biometricCache) return;
    autoAttemptedRef.current = true;
    isPlatformBiometricSupported().then((ok) => {
      if (ok) {
        triggerFingerprintSignIn(true);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setEmailTouched(true);
    setPasswordTouched(true);
    setServerError("");

    const eRes = validateEmailStrict(email);
    const pRes = validatePasswordStrict(password);
    if (!eRes.valid || !pRes.valid) return;

    setIsSubmitting(true);
    setSlowSubmit(false);
    try {
      const reqOpts = { onSlowRequest: (slow) => setSlowSubmit(slow), slowDelayMs: 1400 };
      const res =
        mode === "signup"
          ? await authSignup(eRes.normalized, password, reqOpts)
          : await authLogin(eRes.normalized, password, reqOpts);
      onAuthSuccess(res, { viaBiometric: false });
    } catch (err) {
      setServerError(err.message || "Authentication failed. Please try again.");
    } finally {
      setIsSubmitting(false);
      setSlowSubmit(false);
    }
  };

  return (
    <div className="relative min-h-screen bg-[#090A10] text-[#F8FAFC] flex flex-col items-center justify-center px-4 py-10 overflow-hidden">
      {/* Soft Diffused Ambient Glows */}
      <div
        aria-hidden="true"
        className="ambient-glow-violet pointer-events-none absolute -top-32 left-1/4 w-[32rem] h-[32rem] rounded-full blur-[130px]"
        style={{ background: "radial-gradient(circle, rgba(124,58,237,0.22) 0%, transparent 70%)" }}
      />
      <div
        aria-hidden="true"
        className="ambient-glow-amber pointer-events-none absolute -bottom-32 right-1/4 w-[28rem] h-[28rem] rounded-full blur-[130px]"
        style={{ background: "radial-gradient(circle, rgba(251,146,60,0.14) 0%, transparent 70%)" }}
      />

      <div className="relative z-10 w-full max-w-md space-y-5 animate-in">
        {/* Hero Glass Discs + Headline */}
        <div className="text-center space-y-2">
          <GlassCoinsGraphic compact />
          <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-widest text-[#8E94A8]">
            <ShieldCheck className="w-3.5 h-3.5 text-[#A78BFA]" />
            Spend It Right
          </div>
          <h1 className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#F8FAFC]">
            {mode === "signin" ? (
              <>
                Sign in to your <span className="gradient-accent-text">workspace</span>
              </>
            ) : (
              <>
                Create your <span className="gradient-accent-text">workspace</span>
              </>
            )}
          </h1>
          {(engineWaking || slowSubmit) && (
            <div className="inline-flex items-center gap-2 rounded-full surface-inset px-3 py-1 text-[11px] text-[#C4B5FD]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#A78BFA] animate-pulse" />
              Waking analytics engine...
            </div>
          )}
        </div>

        {/* Frosted Dark Glass Auth Card */}
        <div className="surface-card rounded-2xl p-6 space-y-5">
          {/* Glass Mode Switcher */}
          <div className="grid grid-cols-2 surface-inset rounded-xl p-1 text-sm">
            <button
              type="button"
              onClick={() => switchMode("signin")}
              className={`py-2 rounded-lg font-medium transition-all cursor-pointer ${
                mode === "signin"
                  ? "bg-white/12 text-[#F8FAFC] shadow-sm border border-white/10"
                  : "text-[#8E94A8] hover:text-[#F8FAFC]"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => switchMode("signup")}
              className={`py-2 rounded-lg font-medium transition-all cursor-pointer ${
                mode === "signup"
                  ? "bg-white/12 text-[#F8FAFC] shadow-sm border border-white/10"
                  : "text-[#8E94A8] hover:text-[#F8FAFC]"
              }`}
            >
              Sign Up
            </button>
          </div>

          {/* Returning User Cached Fingerprint Card */}
          {mode === "signin" && biometricCache && (
            <div className="surface-inset rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-medium text-[#8E94A8]">Saved fingerprint</div>
                  <div className="text-sm font-semibold text-[#F8FAFC] tabular-nums">
                    {maskEmail(biometricCache.email)}
                  </div>
                </div>
                <div className="w-9 h-9 rounded-lg bg-violet-500/15 border border-violet-400/25 flex items-center justify-center">
                  <Fingerprint className="w-5 h-5 text-[#C4B5FD]" />
                </div>
              </div>

              <button
                type="button"
                disabled={isBioChecking}
                onClick={() => triggerFingerprintSignIn(false)}
                className="btn-gradient-pill w-full inline-flex items-center justify-center gap-2 rounded-full text-sm font-medium py-2.5 cursor-pointer disabled:opacity-60"
              >
                <Fingerprint className="w-4 h-4" />
                {isBioChecking ? "Verifying..." : "Sign in with Fingerprint"}
              </button>

              {bioStatus && (
                <p className="text-xs text-[#F59E0B] leading-relaxed">{bioStatus}</p>
              )}

              <div className="flex items-center justify-between text-xs pt-0.5">
                <button
                  type="button"
                  onClick={() => setShowPasswordForm((v) => !v)}
                  className="text-[#8E94A8] hover:text-[#F8FAFC] underline underline-offset-2 cursor-pointer"
                >
                  {showPasswordForm ? "Hide password form" : "Use another account"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    onRemoveBiometricCache();
                    setShowPasswordForm(true);
                    setBioStatus("");
                  }}
                  className="text-[#8E94A8] hover:text-[#F59E0B] cursor-pointer"
                >
                  Remove saved fingerprint
                </button>
              </div>
            </div>
          )}

          {/* Email + Password Form */}
          {(mode === "signup" || !biometricCache || showPasswordForm) && (
            <form noValidate onSubmit={handleSubmit} className="space-y-4">
              {serverError && (
                <div
                  role="alert"
                  className="rounded-xl bg-amber-500/12 border border-amber-500/25 text-amber-300 px-3.5 py-2.5 text-xs leading-relaxed"
                >
                  {serverError}
                </div>
              )}

              <div className="space-y-1.5">
                <label htmlFor="auth-email" className="block text-xs font-medium text-[#8E94A8]">
                  Work email (.com)
                </label>
                <input
                  id="auth-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    if (serverError) setServerError("");
                  }}
                  onBlur={() => setEmailTouched(true)}
                  placeholder="name@company.com"
                  className="w-full surface-inset rounded-xl px-3.5 py-2.5 text-sm text-[#F8FAFC] placeholder:text-[#64748B] focus:outline-none focus:ring-2 focus:ring-violet-500/50 focus:border-violet-400/50 transition-shadow"
                />
                {emailTouched && !emailCheck.valid && (
                  <p role="alert" className="text-xs text-[#F59E0B]">
                    {emailCheck.error}
                  </p>
                )}
              </div>

              <div className="space-y-1.5">
                <label htmlFor="auth-password" className="block text-xs font-medium text-[#8E94A8]">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="auth-password"
                    type={showPassword ? "text" : "password"}
                    autoComplete={mode === "signup" ? "new-password" : "current-password"}
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (serverError) setServerError("");
                    }}
                    onBlur={() => setPasswordTouched(true)}
                    placeholder="Min 8 chars, a-z, 0-9 & @#$-_"
                    className="w-full surface-inset rounded-xl pl-3.5 pr-10 py-2.5 text-sm text-[#F8FAFC] placeholder:text-[#64748B] focus:outline-none focus:ring-2 focus:ring-violet-500/50 focus:border-violet-400/50 transition-shadow"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((v) => !v)}
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-[#8E94A8] hover:text-[#F8FAFC] cursor-pointer"
                  >
                    {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>

                {passwordTouched && !pwCheck.valid && (
                  <p role="alert" className="text-xs text-[#F59E0B]">
                    {pwCheck.error}
                  </p>
                )}

                {/* Live Password Checklist */}
                <div className="flex flex-wrap gap-x-3.5 gap-y-1 pt-1 text-[11px]">
                  <span
                    className={`inline-flex items-center gap-1 ${
                      checklist.minLength ? "text-[#10B981] font-medium" : "text-[#8E94A8]"
                    }`}
                  >
                    <Check className="w-3 h-3" />
                    8+ characters
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 ${
                      checklist.allowedCharsOnly ? "text-[#10B981] font-medium" : "text-[#8E94A8]"
                    }`}
                  >
                    <Check className="w-3 h-3" />
                    Only a-z, A-Z, 0-9 &amp; @#$-_
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 ${
                      password.length > 0 && checklist.noSpaces
                        ? "text-[#10B981] font-medium"
                        : "text-[#8E94A8]"
                    }`}
                  >
                    <Check className="w-3 h-3" />
                    No spaces
                  </span>
                </div>
              </div>

              <button
                type="submit"
                disabled={isSubmitting}
                className="btn-gradient-pill w-full rounded-full text-sm font-medium py-2.5 cursor-pointer disabled:cursor-not-allowed"
              >
                {isSubmitting
                  ? slowSubmit
                    ? "Waking analytics engine..."
                    : mode === "signup"
                    ? "Creating account..."
                    : "Signing in..."
                  : mode === "signup"
                  ? "Sign Up"
                  : "Sign In"}
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
