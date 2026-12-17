export const CATEGORY_OPTIONS = [
  { value: "blankets", label: "Blankets" },
  { value: "food", label: "Food" },
  { value: "winter_clothing", label: "Winter Clothing" },
  { value: "medical_kits", label: "Medical Kits" },
  { value: "other", label: "Other" },
];

export const PRIORITY_OPTIONS = [
  { value: "critical", label: "Critical" },
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

export const REQUEST_STATUS_OPTIONS = [
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "fulfilled", label: "Fulfilled" },
];

export const ALLOCATION_STATUS_OPTIONS = [
  { value: "reserved", label: "Reserved" },
  { value: "released", label: "Released" },
  { value: "failed", label: "Failed" },
  { value: "reserving", label: "Reserving" },
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "cancelled", label: "Cancelled" },
];

export const RECOMMENDATION_OUTCOME_OPTIONS = [
  { value: "recommended", label: "Recommended" },
  { value: "insufficient_stock", label: "Insufficient Stock" },
  { value: "already_allocated", label: "Already Allocated" },
  { value: "not_eligible", label: "Not Eligible" },
];

const CATEGORY_LABELS = Object.fromEntries(
  CATEGORY_OPTIONS.map((opt) => [opt.value, opt.label])
);

const PRIORITY_LABELS = Object.fromEntries(
  PRIORITY_OPTIONS.map((opt) => [opt.value, opt.label])
);

export function formatCategory(value) {
  return CATEGORY_LABELS[value] || value || "Other";
}

export function formatPriority(value) {
  return PRIORITY_LABELS[value] || value || "Low";
}

export function formatDate(isoString) {
  if (!isoString) {
    return "—";
  }
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return String(isoString).slice(0, 10);
  }
  return date.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatDateTime(isoString) {
  if (!isoString) {
    return "—";
  }
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return String(isoString);
  }
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function shortId(id) {
  if (!id) {
    return "—";
  }
  return id.length > 12 ? `${id.slice(0, 8)}…` : id;
}
