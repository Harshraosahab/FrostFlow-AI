import styles from "./StatusBadge.module.css";

const STATUS_VARIANTS = {
  checking: { label: "Checking", tone: "info" },
  connected: { label: "Connected", tone: "success" },
  unavailable: { label: "Disconnected", tone: "error" },
  Pending: { label: "Pending", tone: "warning" },
  "In Review": { label: "In Review", tone: "info" },
  Approved: { label: "Approved", tone: "info" },
  Dispatched: { label: "Dispatched", tone: "success" },
  Healthy: { label: "Healthy", tone: "success" },
  "Low Stock": { label: "Low Stock", tone: "warning" },
  Critical: { label: "Critical", tone: "error" },
  "Awaiting Engine": { label: "Awaiting Engine", tone: "neutral" },
  "Needs Stock Review": { label: "Needs Stock Review", tone: "warning" },
  "Pending Review": { label: "Pending Review", tone: "info" },
  "Draft Plan": { label: "Draft Plan", tone: "neutral" },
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
