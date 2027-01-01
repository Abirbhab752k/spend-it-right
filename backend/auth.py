"""Lightweight authentication, strict email/password validation, scrypt hashing, and WebAuthn credential storage."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from data_pipeline.schema import DATA_DIR

SESSION_TTL_SECONDS = 7 * 24 * 3600


def _auth_data_dir() -> Path:
    configured_dir = os.getenv("AUTH_DATA_DIR", "").strip()
    if configured_dir:
        return Path(configured_dir)
    if os.getenv("VERCEL"):
        return Path(os.getenv("TMPDIR", "/tmp")) / "spend-it-right"
    return DATA_DIR

# Username: starts & ends with alphanumeric (single-char ok), allows [A-Za-z0-9._%+-], no ".."
_LOCAL_PART_RE = re.compile(r"^(?:[A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9._%+-]*[A-Za-z0-9])$")
# Domain label: starts & ends with alphanumeric, internal hyphens ok
_DOMAIN_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")
# Password: min 8 chars, ONLY letters, digits (0-9), and @ # $ - _
_PASSWORD_RE = re.compile(r"^[A-Za-z0-9@#$\-_]{8,}$")


class AuthValidationError(ValueError):
    """Raised on invalid email or password rules."""


def validate_email_strict(raw_email: str) -> tuple[bool, str | None, str]:
    """
    Strictly validate email format:
    - No whitespace anywhere
    - Valid username before '@' (starts/ends alphanumeric, [A-Za-z0-9._%+-], no '..')
    - Domain ending strictly in '.com' (case-insensitive), valid labels, no trailing/consecutive dots
    Returns `(is_valid, error_message, normalized_email)`.
    """
    if not isinstance(raw_email, str) or not raw_email:
        return False, "Email address is required.", ""
    if any(ch.isspace() for ch in raw_email):
        return False, "Email cannot contain spaces or whitespace.", ""
    if raw_email.count("@") != 1:
        return False, "Enter a valid email containing a single '@' symbol.", ""

    local, domain = raw_email.split("@", 1)
    if not local:
        return False, "Email username before '@' cannot be empty.", ""
    if ".." in local:
        return False, "Email username cannot contain consecutive dots ('..').", ""
    if not _LOCAL_PART_RE.match(local):
        return (
            False,
            "Username must start and end with a letter or digit and use only letters, digits, or ._%+-",
            "",
        )

    if not domain or domain.startswith(".") or domain.endswith(".") or ".." in domain:
        return False, "Enter a valid domain name ending in .com (e.g., name@company.com).", ""

    labels = domain.split(".")
    if len(labels) < 2 or labels[-1].lower() != "com":
        return False, "Email domain must end in .com (e.g., name@company.com).", ""

    for lbl in labels[:-1]:
        if not _DOMAIN_LABEL_RE.match(lbl):
            return False, "Enter a valid domain name before .com.", ""

    return True, None, f"{local.lower()}@{domain.lower()}"


def validate_password_strict(password: str) -> tuple[bool, str | None]:
    """
    Strictly validate password:
    - Minimum 8 characters
    - ONLY uppercase/lowercase letters (A-Z, a-z), digits (0-9), and @ # $ - _
    - Reject spaces and all other special characters
    """
    if not isinstance(password, str) or not password:
        return False, "Password is required."
    if any(ch.isspace() for ch in password):
        return False, "Password cannot contain spaces."
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not _PASSWORD_RE.match(password):
        return False, "Password may contain only letters (a-z, A-Z), digits (0-9), and @, #, $, -, _."
    return True, None


def hash_password_scrypt(password: str, salt_hex: str | None = None) -> str:
    """Hash password with hashlib.scrypt and random 16-byte per-user salt."""
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"{salt.hex()}${dk.hex()}"


def verify_password_scrypt(password: str, stored_hash: str) -> bool:
    """Constant-time scrypt password verification."""
    if "$" not in stored_hash:
        return False
    salt_hex, expected_hex = stored_hash.split("$", 1)
    try:
        candidate = hash_password_scrypt(password, salt_hex=salt_hex)
    except ValueError:
        return False
    return hmac.compare_digest(candidate, f"{salt_hex}${expected_hex}")


def _load_or_create_secret() -> bytes:
    env_secret = os.getenv("AUTH_SECRET", "").strip()
    if env_secret:
        return env_secret.encode("utf-8")
    data_dir = _auth_data_dir()
    secret_path = data_dir / "private_auth_secret.txt"
    data_dir.mkdir(parents=True, exist_ok=True)
    if secret_path.exists():
        raw = secret_path.read_text(encoding="utf-8").strip()
        if raw:
            return raw.encode("utf-8")
    generated = secrets.token_hex(32)
    secret_path.write_text(generated, encoding="utf-8")
    return generated.encode("utf-8")


class AuthManager:
    """Thread-safe persistent user store with scrypt auth, HMAC tokens, and WebAuthn bindings."""

    def __init__(self, users_path: Path | None = None) -> None:
        self.users_path = users_path or (_auth_data_dir() / "private_users.json")
        self.users_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._secret = _load_or_create_secret()
        self._revoked_tokens: set[str] = set()
        if not self.users_path.exists():
            self._write_store({"users": {}})
        self.seed_demo_judge_account()

    def seed_demo_judge_account(self) -> bool:
        """
        Optionally seed a judge/demo account from `DEMO_JUDGE_EMAIL` and
        `DEMO_JUDGE_PASSWORD` env vars (helpful on ephemeral disks like Render).
        Never hardcodes credentials; skips cleanly if unset or invalid.
        """
        demo_email = os.getenv("DEMO_JUDGE_EMAIL", "").strip()
        demo_pw = os.getenv("DEMO_JUDGE_PASSWORD", "")
        if not demo_email or not demo_pw:
            return False

        ok_email, _, norm_email = validate_email_strict(demo_email)
        ok_pw, _ = validate_password_strict(demo_pw)
        if not ok_email or not ok_pw:
            return False

        with self._lock:
            store = self._read_store()
            if self._find_user_record(store, norm_email) is not None:
                return False
            store["users"][norm_email] = {
                "email": norm_email,
                "password_hash": hash_password_scrypt(demo_pw),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "biometric_credentials": [],
                "seeded_from_env": True,
            }
            self._write_store(store)
        return True

    def _read_store(self) -> dict[str, Any]:
        try:
            data = json.loads(self.users_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("users"), dict):
                return data
        except Exception:  # noqa: BLE001
            pass
        return {"users": {}}

    def _write_store(self, data: dict[str, Any]) -> None:
        tmp_path = self.users_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp_path, self.users_path)

    @staticmethod
    def _find_user_record(store: dict[str, Any], norm_email: str) -> dict[str, Any] | None:
        users = store.get("users", {})
        rec = users.get(norm_email)
        if rec:
            return rec
        for k, candidate in users.items():
            if isinstance(k, str) and k.strip().lower() == norm_email:
                return candidate
            if isinstance(candidate, dict) and str(candidate.get("email", "")).strip().lower() == norm_email:
                return candidate
        return None

    def _sign_token(self, email: str) -> str:
        exp = int(time.time()) + SESSION_TTL_SECONDS
        jti = secrets.token_hex(8)
        payload = f"{email}|{exp}|{jti}"
        sig = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{payload}|{sig}"

    def _verify_token(self, token: str) -> str | None:
        if not token or token in self._revoked_tokens:
            return None
        parts = token.split("|")
        if len(parts) != 4:
            return None
        email, exp_str, jti, sig = parts
        payload = f"{email}|{exp_str}|{jti}"
        expected = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        try:
            if int(exp_str) < int(time.time()):
                return None
        except ValueError:
            return None
        return email

    @staticmethod
    def _public_user(user_rec: dict[str, Any]) -> dict[str, Any]:
        creds = user_rec.get("biometric_credentials") or []
        return {
            "email": user_rec["email"],
            "created_at": user_rec.get("created_at"),
            "has_biometric": len(creds) > 0,
            "biometric_credentials": [
                {
                    "credential_id": c["credential_id"],
                    "label": c.get("label", "Platform Passkey"),
                    "enrolled_at": c.get("enrolled_at"),
                }
                for c in creds
            ],
        }

    def signup(self, email: str, password: str) -> dict[str, Any]:
        ok_email, err_email, norm_email = validate_email_strict(email)
        if not ok_email:
            raise AuthValidationError(err_email or "Invalid email.")
        ok_pw, err_pw = validate_password_strict(password)
        if not ok_pw:
            raise AuthValidationError(err_pw or "Invalid password.")

        with self._lock:
            store = self._read_store()
            if self._find_user_record(store, norm_email) is not None:
                raise FileExistsError("An account with this email already exists. Please sign in.")
            rec = {
                "email": norm_email,
                "password_hash": hash_password_scrypt(password),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "biometric_credentials": [],
            }
            store["users"][norm_email] = rec
            self._write_store(store)

        token = self._sign_token(norm_email)
        return {"token": token, "user": self._public_user(rec)}

    def login(self, email: str, password: str) -> dict[str, Any]:
        ok_email, err_email, norm_email = validate_email_strict(email)
        if not ok_email:
            raise AuthValidationError(err_email or "Invalid email.")
        if not password:
            raise AuthValidationError("Password is required.")

        with self._lock:
            store = self._read_store()
            rec = self._find_user_record(store, norm_email)

        if not rec or not verify_password_scrypt(password, rec.get("password_hash", "")):
            raise PermissionError("Incorrect email or password.")

        token = self._sign_token(norm_email)
        return {"token": token, "user": self._public_user(rec)}

    def logout(self, token: str) -> None:
        if token:
            with self._lock:
                self._revoked_tokens.add(token)

    def get_current_user(self, token: str) -> dict[str, Any]:
        email = self._verify_token(token)
        if not email:
            raise PermissionError("Invalid or expired session.")
        with self._lock:
            store = self._read_store()
            rec = self._find_user_record(store, email)
        if not rec:
            raise PermissionError("Account no longer exists.")
        return self._public_user(rec)

    def register_biometric(
        self,
        token: str,
        credential_id: str,
        label: str = "Platform Biometric",
        authenticator_attachment: str = "platform",
        public_key_b64: str | None = None,
        rp_id: str | None = None,
        origin: str | None = None,
    ) -> dict[str, Any]:
        email = self._verify_token(token)
        if not email:
            raise PermissionError("Invalid or expired session.")
        cred_id = (credential_id or "").strip()
        if not cred_id:
            raise AuthValidationError("credential_id is required.")

        with self._lock:
            store = self._read_store()
            rec = self._find_user_record(store, email)
            if not rec:
                raise PermissionError("Account not found.")
            creds = [c for c in rec.get("biometric_credentials", []) if c.get("credential_id") != cred_id]
            creds.append(
                {
                    "credential_id": cred_id,
                    "label": label,
                    "authenticator_attachment": authenticator_attachment,
                    "public_key_b64": public_key_b64,
                    "rp_id": rp_id,
                    "origin": origin,
                    "enrolled_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            rec["biometric_credentials"] = creds
            store["users"][rec["email"]] = rec
            self._write_store(store)

        return {"user": self._public_user(rec)}

    def biometric_login(self, email: str, credential_id: str) -> dict[str, Any]:
        ok_email, err_email, norm_email = validate_email_strict(email)
        if not ok_email:
            raise AuthValidationError(err_email or "Invalid email.")
        cred_id = (credential_id or "").strip()
        if not cred_id:
            raise AuthValidationError("credential_id is required.")

        with self._lock:
            store = self._read_store()
            rec = self._find_user_record(store, norm_email)

        if not rec:
            raise PermissionError("No enrolled account found for that fingerprint.")
        creds = rec.get("biometric_credentials") or []
        if not any(c.get("credential_id") == cred_id for c in creds):
            raise PermissionError("Saved fingerprint credential is not registered for this account.")

        token = self._sign_token(norm_email)
        return {"token": token, "user": self._public_user(rec)}

    def remove_biometric(self, token: str, credential_id: str | None = None) -> dict[str, Any]:
        email = self._verify_token(token)
        if not email:
            raise PermissionError("Invalid or expired session.")

        with self._lock:
            store = self._read_store()
            rec = store["users"].get(email)
            if not rec:
                raise PermissionError("Account not found.")
            if credential_id:
                rec["biometric_credentials"] = [
                    c for c in rec.get("biometric_credentials", []) if c.get("credential_id") != credential_id
                ]
            else:
                rec["biometric_credentials"] = []
            store["users"][email] = rec
            self._write_store(store)

        return {"user": self._public_user(rec)}
