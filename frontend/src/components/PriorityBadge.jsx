import styles from "./PriorityBadge.module.css";

const PRIORITY_TONES = {
  Critical: "critical",
  High: "high",
  Medium: "medium",
  Low: "low",
};

export function PriorityBadge({ priority }) {
  const tone = PRIORITY_TONES[priority] || "low";
  return (
    <span className={`${styles.badge} ${styles[tone]}`}>
      {priority || "Low"}
    </span>
  );
}
