import styles from "./PriorityBadge.module.css";

const PRIORITY_MAP = {
  critical: { label: "Critical", tone: "critical" },
  high: { label: "High", tone: "high" },
  medium: { label: "Medium", tone: "medium" },
  low: { label: "Low", tone: "low" },
  Critical: { label: "Critical", tone: "critical" },
  High: { label: "High", tone: "high" },
  Medium: { label: "Medium", tone: "medium" },
  Low: { label: "Low", tone: "low" },
};

export function PriorityBadge({ priority }) {
  const config = PRIORITY_MAP[priority] || { label: priority || "Low", tone: "low" };
  return (
    <span className={`${styles.badge} ${styles[config.tone]}`}>
      {config.label}
    </span>
  );
}
