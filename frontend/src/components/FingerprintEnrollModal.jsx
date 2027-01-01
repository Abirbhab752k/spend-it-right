import { useEffect, useState } from "react";
import { Fingerprint } from "lucide-react";
import { biometricRegister } from "../api";
import {
  createPlatformPasskey,
  hasWebAuthnApi,
  isPlatformBiometricSupported,
} from "../utils/webauthn";

export default function FingerprintEnrollModal({
  userEmail,
  token,
  onEnrolled,
  onSkip,
}) {
  const apiAvailable = hasWebAuthnApi();
  const [platformReady, setPlatformReady] = useState(null);
  const [status, setStatus] = useState("");
  const [enrolling, setEnrolling] = useState(false);

  useEffect(() => {
    let active = true;
    isPlatformBiometricSupported().then((ok) => {
      if (active) setPlatformReady(ok);
    });
    return () => {
      active = false;
    };
  }, []);

  const handleEnroll = async () => {
    if (!apiAvailable || enrolling) return;
    setStatus("");
    setEnrolling(true);
    try {
      const cred = await createPlatformPasskey(userEmail, {
        timeoutMs: platformReady === false ? 5000 : 60000,
      });
      const res = await biometricRegister(token, cred);
      onEnrolled(
        {
          email: userEmail,
          credentialId: cred.credential_id,
          enrolledAt: new Date().toISOString(),
        },
        res.user
      );
    } catch (err) {
      setStatus(
        err?.message ||
          "Could not complete fingerprint registration. You can skip and enable it later."
      );
    } finally {
      setEnrolling(false);
    }
  };

  return (
    <div className="relative min-h-screen bg-[#090A10] text-[#F8FAFC] flex items-center justify-center px-4 py-10 overflow-hidden">
      <div
        aria-hidden="true"
        className="ambient-glow-violet pointer-events-none absolute top-1/4 left-1/3 w-[28rem] h-[28rem] rounded-full blur-[130px]"
        style={{ background: "radial-gradient(circle, rgba(124,58,237,0.22) 0%, transparent 72%)" }}
      />

      <div className="surface-card relative z-10 w-full max-w-md rounded-2xl p-6 sm:p-7 space-y-5 animate-in">
        <div className="w-11 h-11 rounded-xl bg-violet-500/15 border border-violet-400/25 flex items-center justify-center">
          <Fingerprint className="w-6 h-6 text-[#C4B5FD]" />
        </div>

        <div className="space-y-1.5">
          <h2 className="text-xl font-semibold tracking-tight text-[#F8FAFC]">
            Enable Fingerprint Sign-In
          </h2>
          <p className="text-sm text-[#8E94A8] leading-relaxed">
            Sign back in with Touch ID or Windows Hello on this device without retyping your password.
          </p>
        </div>

        {!apiAvailable && (
          <div className="rounded-xl bg-amber-500/12 border border-amber-500/25 text-amber-300 px-3.5 py-2.5 text-xs leading-relaxed">
            WebAuthn passkeys are unavailable in this context. Open in Chrome or Safari on localhost/HTTPS, or continue with Skip for now.
          </div>
        )}

        {apiAvailable && platformReady === false && !status && (
          <div className="rounded-xl surface-inset text-[#8E94A8] px-3.5 py-2.5 text-xs leading-relaxed">
            This browser window doesn&apos;t expose Touch ID/Windows Hello. Open in Chrome or Safari on localhost/HTTPS, or continue with Skip for now.
          </div>
        )}

        {status && (
          <div className="rounded-xl bg-amber-500/12 border border-amber-500/25 text-amber-300 px-3.5 py-2.5 text-xs leading-relaxed">
            {status}
          </div>
        )}

        <div className="flex flex-col sm:flex-row gap-2.5 pt-1">
          <button
            type="button"
            disabled={!apiAvailable || enrolling}
            onClick={handleEnroll}
            className="btn-gradient-pill flex-1 inline-flex items-center justify-center gap-2 rounded-full text-sm font-medium py-2.5 px-4 cursor-pointer disabled:cursor-not-allowed"
          >
            <Fingerprint className="w-4 h-4" />
            {enrolling ? "Adding..." : "Add Fingerprint"}
          </button>
          <button
            type="button"
            onClick={onSkip}
            className="btn-glass flex-1 rounded-full text-sm font-medium py-2.5 px-4 cursor-pointer"
          >
            Skip for now
          </button>
        </div>
      </div>
    </div>
  );
}
