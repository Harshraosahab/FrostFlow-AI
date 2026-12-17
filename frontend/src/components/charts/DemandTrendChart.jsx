import { useState } from "react";
import styles from "./Charts.module.css";

export function DemandTrendChart({
  title = "Demand Overview (Sample Data)",
  subtitle = "Daily winter relief requests across demonstration regions",
  data = [],
}) {
  const [hoveredIndex, setHoveredIndex] = useState(null);

  const width = 560;
  const height = 210;
  const padLeft = 36;
  const padRight = 18;
  const padTop = 18;
  const padBottom = 30;
  const chartWidth = width - padLeft - padRight;
  const chartHeight = height - padTop - padBottom;

  const maxRequests = Math.max(...data.map((d) => d.requests), 10);
  const yCeiling = Math.ceil(maxRequests / 10) * 10;

  const points = data.map((point, index) => {
    const x =
      data.length > 1
        ? padLeft + (index / (data.length - 1)) * chartWidth
        : padLeft + chartWidth / 2;
    const y = padTop + chartHeight - (point.requests / yCeiling) * chartHeight;
    return { ...point, x, y, index };
  });

  const polylinePoints = points.map((p) => `${p.x},${p.y}`).join(" ");
  const areaPoints =
    points.length > 0
      ? `${points[0].x},${padTop + chartHeight} ${polylinePoints} ${
          points[points.length - 1].x
        },${padTop + chartHeight}`
      : "";

  const yTicks = [0, 0.5, 1].map((ratio) => ({
    value: Math.round(yCeiling * ratio),
    y: padTop + chartHeight - ratio * chartHeight,
  }));

  const activePoint =
    hoveredIndex !== null && points[hoveredIndex] ? points[hoveredIndex] : null;

  return (
    <section className={styles.chartCard} aria-label={title}>
      <div className={styles.chartHeader}>
        <div>
          <h3 className={styles.chartTitle}>{title}</h3>
          <p className={styles.chartSubtitle}>{subtitle}</p>
        </div>
        <span className={styles.sampleTag}>Sample Data</span>
      </div>

      <div className={styles.svgContainer}>
        {activePoint ? (
          <div className={styles.tooltip} role="status">
            <span className={styles.tooltipDate}>{activePoint.date}</span>
            <span className={styles.tooltipValue}>
              {activePoint.requests} requests · {activePoint.units.toLocaleString()} units
            </span>
          </div>
        ) : null}

        <svg
          viewBox={`0 0 ${width} ${height}`}
          className={styles.svg}
          role="img"
          aria-label="Line chart showing relief demand trend over time"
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

          {areaPoints ? (
            <polygon points={areaPoints} className={styles.areaFill} />
          ) : null}

          {polylinePoints ? (
            <polyline points={polylinePoints} className={styles.trendLine} />
          ) : null}

          {points.map((point) => {
            const isHovered = hoveredIndex === point.index;
            return (
              <g key={point.date}>
                <text
                  x={point.x}
                  y={height - 8}
                  textAnchor="middle"
                  className={styles.xLabel}
                >
                  {point.date}
                </text>

                <circle
                  cx={point.x}
                  cy={point.y}
                  r={isHovered ? 5 : 3.5}
                  className={isHovered ? styles.pointActive : styles.point}
                />

                <circle
                  cx={point.x}
                  cy={point.y}
                  r={16}
                  fill="transparent"
                  className={styles.hitTarget}
                  tabIndex={0}
                  aria-label={`${point.date}: ${point.requests} requests, ${point.units} units`}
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
