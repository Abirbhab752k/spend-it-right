const LOCAL_PART_RE = /^(?:[A-Za-z0-9]|[A-Za-z0-9][A-Za-z0-9._%+-]*[A-Za-z0-9])$/;
const DOMAIN_LABEL_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$/;
const PASSWORD_RE = /^[A-Za-z0-9@#$\-_]{8,}$/;

export function validateEmailStrict(rawEmail) {
  if (typeof rawEmail !== "string" || !rawEmail) {
    return { valid: false, error: "Email address is required.", normalized: "" };
  }
  if (/\s/.test(rawEmail)) {
    return { valid: false, error: "Email cannot contain spaces or whitespace.", normalized: "" };
  }
  const parts = rawEmail.split("@");
  if (parts.length !== 2) {
    return { valid: false, error: "Enter a valid email containing a single '@' symbol.", normalized: "" };
  }
  const [local, domain] = parts;
  if (!local) {
    return { valid: false, error: "Email username before '@' cannot be empty.", normalized: "" };
  }
  if (local.includes("..")) {
    return { valid: false, error: "Email username cannot contain consecutive dots ('..').", normalized: "" };
  }
  if (!LOCAL_PART_RE.test(local)) {
    return {
      valid: false,
      error: "Username must start and end with a letter or digit and use only letters, digits, or ._%+-",
      normalized: "",
    };
  }
  if (!domain || domain.startsWith(".") || domain.endsWith(".") || domain.includes("..")) {
    return {
      valid: false,
      error: "Enter a valid domain name ending in .com (e.g., name@company.com).",
      normalized: "",
    };
  }
  const labels = domain.split(".");
  if (labels.length < 2 || labels[labels.length - 1].toLowerCase() !== "com") {
    return {
      valid: false,
      error: "Email domain must end strictly in .com (e.g., name@company.com).",
      normalized: "",
    };
  }
  for (let i = 0; i < labels.length - 1; i += 1) {
    if (!DOMAIN_LABEL_RE.test(labels[i])) {
      return { valid: false, error: "Enter a valid domain name before .com.", normalized: "" };
    }
  }
  return { valid: true, error: null, normalized: `${local.toLowerCase()}@${domain.toLowerCase()}` };
}

export function getPasswordChecklist(password) {
  const val = typeof password === "string" ? password : "";
  const minLength = val.length >= 8;
  const noSpaces = val.length > 0 ? !/\s/.test(val) : true;
  const allowedCharsOnly = val.length > 0 && /^[A-Za-z0-9@#$\-_]+$/.test(val);
  const valid = PASSWORD_RE.test(val);
  return {
    minLength,
    noSpaces,
    allowedCharsOnly,
    valid,
  };
}

export function validatePasswordStrict(password) {
  if (typeof password !== "string" || !password) {
    return { valid: false, error: "Password is required." };
  }
  if (/\s/.test(password)) {
    return { valid: false, error: "Password cannot contain spaces." };
  }
  if (password.length < 8) {
    return { valid: false, error: "Password must be at least 8 characters long." };
  }
  if (!PASSWORD_RE.test(password)) {
    return {
      valid: false,
      error: "Password may contain only letters (a-z, A-Z), digits (0-9), and @, #, $, -, _.",
    };
  }
  return { valid: true, error: null };
}
