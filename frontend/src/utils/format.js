/**
 * Unified en-IN formatting across all currency amounts, view counts, and tooltips.
 */
export function formatINR(amount) {
  if (amount === null || amount === undefined || Number.isNaN(Number(amount))) {
    return "₹0";
  }
  const rounded = Math.round(Number(amount));
  const sign = rounded < 0 ? "-" : "";
  const formatted = new Intl.NumberFormat("en-IN").format(Math.abs(rounded));
  return `${sign}₹${formatted}`;
}

export function formatCount(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "0";
  return new Intl.NumberFormat("en-IN").format(Math.round(Number(n)));
}

export function formatShortAxisIN(n) {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "0";
  const val = Number(n);
  if (Math.abs(val) >= 10_000_000) return `${(val / 10_000_000).toFixed(1)}Cr`;
  if (Math.abs(val) >= 100_000) return `${(val / 100_000).toFixed(1)}L`;
  if (Math.abs(val) >= 1_000) return `${(val / 1_000).toFixed(0)}K`;
  return String(Math.round(val));
}

export function humanizeLabel(str) {
  if (!str) return "";
  return String(str)
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}
