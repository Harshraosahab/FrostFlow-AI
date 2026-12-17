import styles from "./Charts.module.css";

const PRIORITY_COLORS = {
  Critical: "#b91c1c",
  High: "#c2410c",
  Medium: "#0369a1",
  Low: "#64748b",
};

export function PriorityBreakdownChart({
  title = "Priority Distribution",
  subtitle = "Breakdown across relief requests",
  tag = "Sample Data",
  items = [],
}) {
  const total = items.reduce((sum, item) => sum + item.count, 0);

  return (
    <section className={styles.chartCard} aria-label={title}>
      <div className={styles.chartHeader}>
        <div>
          <h3 className={styles.chartTitle}>{title}</h3>
          <p className={styles.chartSubtitle}>{subtitle}</p>
        </div>
        {tag ? <span className={styles.sampleTag}>{tag}</span> : null}
      </div>

      <div className={styles.barList}>
        {items.map((item) => {
          const percent = total > 0 ? Math.round((item.count / total) * 100) : 0;
          return (
            <div key={item.label} className={styles.barRow}>
              <div className={styles.barMeta}>
                <span className={styles.barLabel}>
                  <span
                    className={styles.swatch}
                    style={{
                      backgroundColor: PRIORITY_COLORS[item.label] || "#64748b",
                    }}
                    aria-hidden="true"
                  />
                  {item.label}
                </span>
                <span className={styles.barValue}>
                  {item.count} ({percent}%)
                </span>
              </div>
              <div className={styles.track}>
                <div
                  className={styles.fill}
                  style={{
                    width: `${percent}%`,
                    backgroundColor: PRIORITY_COLORS[item.label] || "#64748b",
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
