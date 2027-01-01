const TOKEN_KEY = "spend_it_right_auth_token";
const BIOMETRIC_CACHE_KEY = "spend_it_right_biometric_cache";
const CLICK_FX_KEY = "spend_it_right_click_fx";
const MAYA_GENDER_KEY = "maya_voice_gender";
const MAYA_AUTOSPEAK_KEY = "maya_autospeak";

export function maskEmail(email) {
  if (!email || !email.includes("@")) return email || "";
  const [local, domain] = email.split("@");
  if (local.length <= 2) return `${local[0]}***@${domain}`;
  return `${local.slice(0, 2)}***@${domain}`;
}

export function getStoredToken() {
  try {
    return localStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export function setStoredToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore storage quota errors
  }
}

export function getBiometricCache() {
  try {
    const raw = localStorage.getItem(BIOMETRIC_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (parsed?.email && parsed?.credentialId) return parsed;
    return null;
  } catch {
    return null;
  }
}

export function setBiometricCache(entry) {
  try {
    if (entry) localStorage.setItem(BIOMETRIC_CACHE_KEY, JSON.stringify(entry));
    else localStorage.removeItem(BIOMETRIC_CACHE_KEY);
  } catch {
    // ignore
  }
}

export function isTourDone(email) {
  if (!email) return false;
  try {
    return localStorage.getItem(`maya_tour_done:${email.toLowerCase()}`) === "1";
  } catch {
    return false;
  }
}

export function markTourDone(email) {
  if (!email) return;
  try {
    localStorage.setItem(`maya_tour_done:${email.toLowerCase()}`, "1");
  } catch {
    // ignore
  }
}

export function resetTourDone(email) {
  if (!email) return;
  try {
    localStorage.removeItem(`maya_tour_done:${email.toLowerCase()}`);
  } catch {
    // ignore
  }
}

export function getClickFxPref() {
  try {
    const v = localStorage.getItem(CLICK_FX_KEY);
    return v === null ? true : v === "1";
  } catch {
    return true;
  }
}

export function setClickFxPref(enabled) {
  try {
    localStorage.setItem(CLICK_FX_KEY, enabled ? "1" : "0");
  } catch {
    // ignore
  }
}

export function getMayaVoicePrefs() {
  try {
    return {
      gender: localStorage.getItem(MAYA_GENDER_KEY) === "male" ? "male" : "female",
      autoSpeak: localStorage.getItem(MAYA_AUTOSPEAK_KEY) === "1",
    };
  } catch {
    return { gender: "female", autoSpeak: false };
  }
}

export function setMayaVoicePrefs({ gender, autoSpeak }) {
  try {
    if (gender) localStorage.setItem(MAYA_GENDER_KEY, gender);
    if (typeof autoSpeak === "boolean") localStorage.setItem(MAYA_AUTOSPEAK_KEY, autoSpeak ? "1" : "0");
  } catch {
    // ignore
  }
}

function bufferToBase64Url(buf) {
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function base64UrlToBuffer(b64url) {
  const pad = "=".repeat((4 - (b64url.length % 4)) % 4);
  const b64 = (b64url + pad).replace(/-/g, "+").replace(/_/g, "/");
  const binary = atob(b64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return bytes.buffer;
}

export function hasWebAuthnApi() {
  if (typeof window === "undefined") return false;
  return Boolean(window.isSecureContext && window.PublicKeyCredential);
}

export async function isPlatformBiometricSupported() {
  if (!hasWebAuthnApi()) return false;
  try {
    return await window.PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
  } catch {
    return false;
  }
}

export function formatWebAuthnError(err) {
  const name = err?.name || "";
  if (name === "NotAllowedError") {
    return "Biometric prompt was cancelled or blocked in this browser window. Open in Chrome or Safari on localhost/HTTPS, or continue with Skip for now.";
  }
  if (name === "NotSupportedError") {
    return "This browser window doesn't expose Touch ID/Windows Hello. Open in Chrome or Safari on localhost/HTTPS, or continue with Skip for now.";
  }
  if (name === "SecurityError") {
    const isIpv4 = /^\d+\.\d+\.\d+\.\d+$/.test(window.location.hostname || "");
    if (isIpv4) {
      return "Passkeys require a hostname like http://localhost:5173 or HTTPS (numeric IPs such as 127.0.0.1 are blocked by browsers). Open on localhost or tap Skip for now.";
    }
    return "Passkeys cannot run on this origin or iframe context. Open directly in Chrome or Safari over HTTPS/localhost, or continue with Skip for now.";
  }
  if (name === "InvalidStateError") {
    return "A passkey for this account already exists on this device. Try Sign in with Fingerprint or Skip for now.";
  }
  return err?.message || "Could not complete fingerprint verification. Continue with Skip for now.";
}

export async function createPlatformPasskey(email, options = {}) {
  if (!hasWebAuthnApi()) {
    throw new Error(
      "This browser window doesn't expose WebAuthn passkeys. Open in Chrome or Safari on localhost/HTTPS, or continue with Skip for now."
    );
  }
  const challenge = new Uint8Array(32);
  crypto.getRandomValues(challenge);
  const userId = new TextEncoder().encode(email);
  const rpId = window.location.hostname;
  const timeoutMs = Number(options.timeoutMs) > 0 ? Number(options.timeoutMs) : 60000;

  const abortCtrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  let raceTimer = null;

  try {
    const createPromise = navigator.credentials.create({
      ...(abortCtrl ? { signal: abortCtrl.signal } : {}),
      publicKey: {
        challenge,
        rp: {
          name: "Spend It Right",
          id: rpId,
        },
        user: {
          id: userId,
          name: email,
          displayName: email,
        },
        pubKeyCredParams: [
          { type: "public-key", alg: -7 },
          { type: "public-key", alg: -257 },
        ],
        authenticatorSelection: {
          authenticatorAttachment: "platform",
          userVerification: "required",
          residentKey: "preferred",
        },
        timeout: timeoutMs,
      },
    });
    createPromise.catch(() => {});

    const timeoutPromise = new Promise((_, reject) => {
      raceTimer = window.setTimeout(() => {
        try {
          abortCtrl?.abort();
        } catch {
          // ignore
        }
        const e = new Error("Passkey prompt timed out without response.");
        e.name = "NotSupportedError";
        reject(e);
      }, timeoutMs + 300);
    });

    const cred = await Promise.race([createPromise, timeoutPromise]);

    if (!cred) {
      throw new Error("Fingerprint registration was cancelled.");
    }

    return {
      credential_id: cred.id || bufferToBase64Url(cred.rawId),
      authenticator_attachment: cred.authenticatorAttachment || "platform",
      label: "Device Fingerprint / Passkey",
      rp_id: rpId,
      origin: window.location.origin,
    };
  } catch (err) {
    throw new Error(formatWebAuthnError(err));
  } finally {
    if (raceTimer !== null) window.clearTimeout(raceTimer);
  }
}

export async function verifyPlatformPasskey(credentialId, options = {}) {
  if (!hasWebAuthnApi()) {
    throw new Error(
      "This browser window doesn't expose WebAuthn passkeys. Open in Chrome or Safari on localhost/HTTPS, or use your password."
    );
  }
  const challenge = new Uint8Array(32);
  crypto.getRandomValues(challenge);
  const rpId = window.location.hostname;
  const timeoutMs = Number(options.timeoutMs) > 0 ? Number(options.timeoutMs) : 45000;
  const abortCtrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  let raceTimer = null;

  try {
    const getPromise = navigator.credentials.get({
      ...(abortCtrl ? { signal: abortCtrl.signal } : {}),
      publicKey: {
        challenge,
        rpId,
        allowCredentials: [
          {
            id: base64UrlToBuffer(credentialId),
            type: "public-key",
          },
        ],
        userVerification: "required",
        timeout: timeoutMs,
      },
    });
    getPromise.catch(() => {});

    const timeoutPromise = new Promise((_, reject) => {
      raceTimer = window.setTimeout(() => {
        try {
          abortCtrl?.abort();
        } catch {
          // ignore
        }
        const e = new Error("Passkey assertion timed out without response.");
        e.name = "NotSupportedError";
        reject(e);
      }, timeoutMs + 300);
    });

    const assertion = await Promise.race([getPromise, timeoutPromise]);

    if (!assertion) {
      throw new Error("Fingerprint verification cancelled.");
    }
    return {
      credential_id: assertion.id || credentialId,
      rp_id: rpId,
      origin: window.location.origin,
    };
  } catch (err) {
    throw new Error(formatWebAuthnError(err));
  } finally {
    if (raceTimer !== null) window.clearTimeout(raceTimer);
  }
}
