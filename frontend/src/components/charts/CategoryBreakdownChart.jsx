import styles from "./Charts.module.css";

export function CategoryBreakdownChart({
  title = "Relief Category Distribution",
  subtitle = "Requested units by winter relief supply category",
  tag = "Sample Data",
  items = [],
}) {
  const maxUnits = Math.max(...items.map((item) => item.units), 1);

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
          const widthPercent =
            item.units > 0
              ? Math.max(Math.round((item.units / maxUnits) * 100), 4)
              : 0;
          return (
            <div key={item.category} className={styles.barRow}>
              <div className={styles.barMeta}>
                <span className={styles.barLabel}>{item.category}</span>
                <span className={styles.barValue}>
                  {item.units.toLocaleString()} units ({item.requests} req)
                </span>
              </div>
              <div className={styles.track}>
                <div
                  className={styles.fillAccent}
                  style={{ width: `${widthPercent}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
