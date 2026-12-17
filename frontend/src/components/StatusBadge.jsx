import { CONNECTION_STATES } from "../hooks/useBackendHealth";
import styles from "./StatusBadge.module.css";

const STATUS_LABELS = {
  [CONNECTION_STATES.CHECKING]: "Checking API",
  [CONNECTION_STATES.CONNECTED]: "API Connected",
  [CONNECTION_STATES.UNAVAILABLE]: "API Unavailable",
};

export function StatusBadge({ status }) {
  const label = STATUS_LABELS[status] || STATUS_LABELS[CONNECTION_STATES.UNAVAILABLE];

  return (
    <span
      className={`${styles.badge} ${styles[status] || styles.unavailable}`}
      role="status"
      aria-live="polite"
    >
      <span className={styles.dot} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}
