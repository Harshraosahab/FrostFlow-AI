import { useState } from "react";
import styles from "./Charts.module.css";

function formatShortDate(isoDate) {
  if (!isoDate) {
    return "";
  }
  const parts = String(isoDate).split("-");
  if (parts.length !== 3) {
    return String(isoDate);
  }
  return `${parts[1]}/${parts[2]}`;
}

export function DemandForecastChart({
  title,
  subtitle,
  tagLabel,
  historySeries = [],
  forecastSeries = [],
}) {
  const [hoveredIndex, setHoveredIndex] = useState(null);

  const combined = [
    ...historySeries.map((point) => ({
      date: point.date,
      quantity: point.quantity,
      kind: "Historical",
      meta: `${point.request_count} request(s)`,
    })),
    ...forecastSeries.map((point) => ({
      date: point.forecast_date,
      quantity: point.predicted_quantity,
      kind: "Predicted",
      meta: point.forecasting_method,
    })),
  ];

  const width = 680;
  const height = 240;
  const padLeft = 46;
  const padRight = 20;
  const padTop = 24;
  const padBottom = 34;
  const chartWidth = width - padLeft - padRight;
  const chartHeight = height - padTop - padBottom;

  const maxQuantity = Math.max(...combined.map((p) => p.quantity), 10);
  const yCeiling = Math.ceil(maxQuantity / 10) * 10;

  const points = combined.map((point, index) => {
    const x =
      combined.length > 1
        ? padLeft + (index / (combined.length - 1)) * chartWidth
        : padLeft + chartWidth / 2;
    const y = padTop + chartHeight - (point.quantity / yCeiling) * chartHeight;
    return { ...point, x, y, index };
  });

  const splitIndex = historySeries.length;
  const historyPoints = points.slice(0, splitIndex);
  const forecastPoints =
    splitIndex > 0 && points.length > splitIndex
      ? points.slice(splitIndex - 1)
      : points.slice(splitIndex);

  const historyPolyline = historyPoints.map((p) => `${p.x},${p.y}`).join(" ");
  const forecastPolyline = forecastPoints.map((p) => `${p.x},${p.y}`).join(" ");
  const historyArea =
    historyPoints.length > 0
      ? `${historyPoints[0].x},${padTop + chartHeight} ${historyPolyline} ${
          historyPoints[historyPoints.length - 1].x
        },${padTop + chartHeight}`
      : "";

  const splitX =
    splitIndex > 0 && splitIndex < points.length
      ? (points[splitIndex - 1].x + points[splitIndex].x) / 2
      : null;

  const yTicks = [0, 0.5, 1].map((ratio) => ({
    value: Math.round(yCeiling * ratio),
    y: padTop + chartHeight - ratio * chartHeight,
  }));

  const labelStep = Math.max(1, Math.ceil(points.length / 8));
  const activePoint =
    hoveredIndex !== null && points[hoveredIndex] ? points[hoveredIndex] : null;

  return (
    <section className={styles.chartCard} aria-label={title}>
      <div className={styles.chartHeader}>
        <div>
          <h3 className={styles.chartTitle}>{title}</h3>
          <p className={styles.chartSubtitle}>{subtitle}</p>
        </div>
        <div className={styles.legendGroup}>
          <span className={styles.legendItem}>
            <span className={styles.legendSolid} aria-hidden="true" />
            Historical
          </span>
          <span className={styles.legendItem}>
            <span className={styles.legendDashed} aria-hidden="true" />
            7-Day Forecast
          </span>
          {tagLabel ? <span className={styles.sampleTag}>{tagLabel}</span> : null}
        </div>
      </div>

      <div className={styles.svgContainer}>
        {activePoint ? (
          <div className={styles.tooltip} role="status">
            <span className={styles.tooltipDate}>
              {activePoint.date} ({activePoint.kind})
            </span>
            <span className={styles.tooltipValue}>
              {activePoint.quantity.toLocaleString()} units
            </span>
          </div>
        ) : null}

        <svg
          viewBox={`0 0 ${width} ${height}`}
          className={styles.svg}
          role="img"
          aria-label="Chart comparing historical demand and 7-day predicted demand"
        >
          {yTicks.map((tick) => (
            <g key={tick.value}>
              <line
                x1={padLeft}
                y1={tick.y}
                x2={width - padRight}
                y2={tick.y}
                className={styles.gridLine}
              />
              <text x={padLeft - 8} y={tick.y + 4} className={styles.yLabel}>
                {tick.value}
              </text>
            </g>
          ))}

          {splitX !== null ? (
            <line
              x1={splitX}
              y1={padTop}
              x2={splitX}
              y2={padTop + chartHeight}
              className={styles.splitLine}
            />
          ) : null}

          {historyArea ? (
            <polygon points={historyArea} className={styles.areaFill} />
          ) : null}

          {historyPolyline ? (
            <polyline points={historyPolyline} className={styles.trendLine} />
          ) : null}

          {forecastPolyline ? (
            <polyline
              points={forecastPolyline}
              className={styles.forecastLine}
            />
          ) : null}

          {points.map((point) => {
            const isHovered = hoveredIndex === point.index;
            const isForecast = point.kind === "Predicted";
            const isLast = point.index === points.length - 1;
            const tooCloseToEnd =
              !isLast && points.length - 1 - point.index < Math.max(2, Math.ceil(labelStep / 2));
            const showXLabel =
              isLast || (point.index % labelStep === 0 && !tooCloseToEnd);

            return (
              <g key={`${point.kind}-${point.date}-${point.index}`}>
                {showXLabel ? (
                  <text
                    x={point.x}
                    y={height - 10}
                    textAnchor="middle"
                    className={styles.xLabel}
                  >
                    {formatShortDate(point.date)}
                  </text>
                ) : null}

                <circle
                  cx={point.x}
                  cy={point.y}
                  r={isHovered ? 5 : 3}
                  className={
                    isHovered
                      ? styles.pointActive
                      : isForecast
                      ? styles.forecastPoint
                      : styles.point
                  }
                />

                <circle
                  cx={point.x}
                  cy={point.y}
                  r={12}
                  fill="transparent"
                  className={styles.hitTarget}
                  tabIndex={0}
                  aria-label={`${point.date} (${point.kind}): ${point.quantity} units`}
                  onMouseEnter={() => setHoveredIndex(point.index)}
                  onMouseLeave={() => setHoveredIndex(null)}
                  onFocus={() => setHoveredIndex(point.index)}
                  onBlur={() => setHoveredIndex(null)}
                />
              </g>
            );
          })}
        </svg>
      </div>
    </section>
  );
}
