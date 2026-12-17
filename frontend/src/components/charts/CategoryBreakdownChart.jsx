import styles from "./Charts.module.css";

export function CategoryBreakdownChart({
  title = "Relief Category Distribution",
  subtitle = "Requested units by winter relief supply category",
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
        <span className={styles.sampleTag}>Sample Data</span>
      </div>

      <div className={styles.barList}>
        {items.map((item) => {
          const widthPercent = Math.max(Math.round((item.units / maxUnits) * 100), 4);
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
