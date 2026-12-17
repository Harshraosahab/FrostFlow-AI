import styles from "./MetricCard.module.css";

export function MetricCard({ label, value, caption, tag = "Sample Data" }) {
  return (
    <article className={styles.card}>
      <div className={styles.header}>
        <span className={styles.label}>{label}</span>
        {tag ? <span className={styles.tag}>{tag}</span> : null}
      </div>
      <div className={styles.value}>{value}</div>
      {caption ? <p className={styles.caption}>{caption}</p> : null}
    </article>
  );
}
