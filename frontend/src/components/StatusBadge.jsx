import styles from "./StatusBadge.module.css";

const STATUS_VARIANTS = {
  checking: { label: "Checking", tone: "info" },
  connected: { label: "Connected", tone: "success" },
  degraded: { label: "DB Offline", tone: "warning" },
  unavailable: { label: "Disconnected", tone: "error" },

  pending: { label: "Pending", tone: "warning" },
  approved: { label: "Approved", tone: "info" },
  rejected: { label: "Rejected", tone: "error" },
  fulfilled: { label: "Fulfilled", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" },

  in_stock: { label: "In Stock", tone: "success" },
  low_stock: { label: "Low Stock", tone: "warning" },
  out_of_stock: { label: "Out of Stock", tone: "error" },
};

export function StatusBadge({ status, labelOverride }) {
  const config = STATUS_VARIANTS[status] || {
    label: status || "Unknown",
    tone: "neutral",
  };
  const label = labelOverride || config.label;

  return (
    <span className={`${styles.badge} ${styles[config.tone]}`} role="status">
      <span className={styles.dot} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
