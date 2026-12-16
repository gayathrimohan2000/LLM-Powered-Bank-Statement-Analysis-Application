export function money(value, currency) {
  if (value === null || value === undefined || value === "") return "—";
  const n = Number(value);
  const cur = currency && currency !== "N/A" ? currency : null;
  try {
    return new Intl.NumberFormat(cur === "INR" ? "en-IN" : "en-US", cur ? { style: "currency", currency: cur, maximumFractionDigits: 2 } : { maximumFractionDigits: 2 }).format(n);
  } catch {
    return `${cur || ""} ${n.toFixed(2)}`;
  }
}

export function compact(value) {
  const n = Number(value || 0);
  return new Intl.NumberFormat("en-IN", { notation: "compact", maximumFractionDigits: 1 }).format(n);
}

export function num(value) {
  return new Intl.NumberFormat("en-IN").format(Number(value || 0));
}

export function date(value) {
  if (!value) return "—";
  return new Date(value).toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

export function datetime(value) {
  if (!value) return "—";
  return new Date(value).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function bytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export const STATUS_COLOR = {
  completed: "success", finalized: "success", verified: "success", auto_verified: "success", confirmed: "success", approved: "success",
  queued: "default", uploaded: "default", running: "info", extracting: "info", understanding: "info", validating: "info",
  finalizing: "info", classifying: "info", needs_review: "warning", pending_review: "warning", pending: "warning", partial: "warning",
  balanced: "success", mismatch: "error", unknown: "default", unbalanced: "error",
  duplicate: "default", failed: "error", rejected: "error", cancelled: "default", corrected: "success", dismissed: "default",
};

export const label = (s) => (s || "").replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
