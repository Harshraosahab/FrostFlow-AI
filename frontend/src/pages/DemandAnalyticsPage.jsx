import { useCallback, useEffect, useMemo, useState } from "react";
import { DataTable } from "../components/DataTable";
import { DemoNotice } from "../components/DemoNotice";
import { ErrorState } from "../components/ErrorState";
import { RefreshIcon } from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { StatusBadge } from "../components/StatusBadge";
import { DemandForecastChart } from "../components/charts/DemandForecastChart";
import {
  CATEGORY_OPTIONS,
  formatCategory,
  formatDate,
  formatDateTime,
} from "../data/constants";
import {
  fetchDemandForecast,
  fetchForecastSummary,
} from "../services/analyticsService";
import workspace from "../styles/Workspace.module.css";
import styles from "./DemandAnalyticsPage.module.css";

const METHOD_LABELS = {
  random_forest_regressor: "Random Forest (ML)",
  rolling_average_baseline: "Rolling Avg Baseline",
  insufficient_data: "Insufficient Data",
};

const HISTORY_WINDOW_OPTIONS = [
  { value: "14", label: "Last 14 days" },
  { value: "30", label: "Last 30 days" },
  { value: "60", label: "Last 60 days" },
];

export function DemandAnalyticsPage() {
  const [dataSource, setDataSource] = useState("live");
  const [historyDays, setHistoryDays] = useState("30");
  const [selectedCategory, setSelectedCategory] = useState("blankets");

  const [forecastData, setForecastData] = useState(null);
  const [summaryData, setSummaryData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const loadAnalytics = useCallback(
    async ({ refresh = false, signal } = {}) => {
      setIsLoading(true);
      setLoadError(null);
      try {
        const params = {
          history_days: Number(historyDays),
          source: dataSource,
          ...(refresh ? { refresh: true } : {}),
        };
        const [forecastPayload, summaryPayload] = await Promise.all([
          fetchDemandForecast(params, { signal }),
          fetchForecastSummary(params, { signal }),
        ]);
        setForecastData(forecastPayload);
        setSummaryData(summaryPayload);
      } catch (error) {
        if (error.code === "request_aborted") {
          return;
        }
        setLoadError(
          error.message || "Unable to load demand forecast from backend."
        );
      } finally {
        setIsLoading(false);
      }
    },
    [dataSource, historyDays]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadAnalytics({ signal: controller.signal });
    return () => controller.abort();
  }, [loadAnalytics]);

  const categories = forecastData?.categories || [];

  const activeCategoryForecast = useMemo(
    () =>
      categories.find((item) => item.category === selectedCategory) ||
      categories[0] ||
      null,
    [categories, selectedCategory]
  );

  const inventoryComparisonRows = useMemo(
    () => categories.map((item) => item.inventory_comparison),
    [categories]
  );

  const isDemo = dataSource === "demo";
  const sourceTag = isDemo ? "Sample Data" : "Live DB";

  const breakdownColumns = [
    {
      key: "category",
      header: "Category",
      render: (row) => (
        <span style={{ fontWeight: 600 }}>{formatCategory(row.category)}</span>
      ),
    },
    {
      key: "historical_total",
      header: "Historical Demand",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.historical_total.toLocaleString()} ({row.active_days}d)
        </span>
      ),
    },
    {
      key: "total_predicted_demand",
      header: "7-Day Predicted",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric} style={{ fontWeight: 600 }}>
          {row.data_sufficiency === "insufficient_data" &&
          row.request_count === 0
            ? "—"
            : `${row.total_predicted_demand.toLocaleString()} units`}
        </span>
      ),
    },
    {
      key: "recent_trend",
      header: "Trend",
      render: (row) => <StatusBadge status={row.recent_trend} />,
    },
    {
      key: "forecasting_method",
      header: "Method",
      render: (row) =>
        METHOD_LABELS[row.forecasting_method] || row.forecasting_method,
    },
    {
      key: "reliability",
      header: "Reliability",
      render: (row) => <StatusBadge status={row.reliability} />,
    },
    {
      key: "inspect",
      header: "Chart & Details",
      align: "right",
      render: (row) => (
        <button
          type="button"
          onClick={() => setSelectedCategory(row.category)}
          className={workspace.tableActionButton}
          disabled={row.category === activeCategoryForecast?.category}
        >
          {row.category === activeCategoryForecast?.category
            ? "Selected"
            : "Inspect"}
        </button>
      ),
    },
  ];

  const comparisonColumns = [
    {
      key: "category",
      header: "Category",
      render: (row) => (
        <span style={{ fontWeight: 600 }}>{formatCategory(row.category)}</span>
      ),
    },
    {
      key: "physical_stock",
      header: "Physical Stock",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.physical_stock.toLocaleString()}
        </span>
      ),
    },
    {
      key: "reserved_stock",
      header: "Reserved",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.reserved_stock.toLocaleString()}
        </span>
      ),
    },
    {
      key: "current_available_stock",
      header: "Available (Unreserved)",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric} style={{ fontWeight: 600 }}>
          {row.current_available_stock.toLocaleString()}
        </span>
      ),
    },
    {
      key: "predicted_demand",
      header: "Predicted 7-Day Demand",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.predicted_demand.toLocaleString()}
        </span>
      ),
    },
    {
      key: "potential_shortage",
      header: "Potential Shortage",
      align: "right",
      render: (row) => (
        <span
          className={`${workspace.numeric} ${
            row.potential_shortage > 0 ? styles.shortageText : ""
          }`}
        >
          {row.potential_shortage > 0
            ? row.potential_shortage.toLocaleString()
            : "0"}
        </span>
      ),
    },
    {
      key: "potential_surplus",
      header: "Potential Surplus",
      align: "right",
      render: (row) => (
        <span
          className={`${workspace.numeric} ${
            row.potential_surplus > 0 ? styles.surplusText : ""
          }`}
        >
          {row.potential_surplus.toLocaleString()}
        </span>
      ),
    },
    {
      key: "data_sufficiency",
      header: "Forecast Basis",
      render: (row) => <StatusBadge status={row.data_sufficiency} />,
    },
  ];

  const increasingLabel = summaryData?.increasing_demand_categories?.length
    ? summaryData.increasing_demand_categories.map(formatCategory).join(", ")
    : "None detected";

  const attentionCount = summaryData
    ? summaryData.insufficient_data_categories.length
    : 0;

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h2 className={workspace.heading}>Demand Analytics &amp; Forecasting</h2>
          <p className={workspace.subheading}>
            Analyze historical MongoDB relief demand, generate 7-day supply
            forecasts, and compare predicted demand against unreserved stock.
          </p>
        </div>

        <button
          type="button"
          onClick={() => loadAnalytics({ refresh: true })}
          disabled={isLoading}
          className={workspace.secondaryButton}
        >
          <RefreshIcon
            size={14}
            className={isLoading ? styles.spinning : ""}
          />
          <span>{isLoading ? "Refreshing..." : "Refresh Forecast"}</span>
        </button>
      </div>

      {isDemo ? (
        <DemoNotice
          title="Isolated 28-Day Demonstration Dataset Active"
          message="Predictions shown below run the real Pandas and scikit-learn RandomForestRegressor pipeline against an isolated in-memory sample dataset. Production MongoDB collections are untouched; inventory comparison still reads live stock."
        />
      ) : (
        <DemoNotice
          title="Live MongoDB Forecasting Mode"
          message="Aggregating actual historical records from relief_requests. Categories below minimum thresholds explicitly report insufficient_data instead of fabricating predictions."
        />
      )}

      <section className={workspace.filterPanel} aria-label="Forecast controls">
        <div className={styles.filterGroup}>
          <label htmlFor="forecast-source" className={styles.filterLabel}>
            Historical data source
          </label>
          <select
            id="forecast-source"
            value={dataSource}
            onChange={(e) => setDataSource(e.target.value)}
            className={styles.select}
          >
            <option value="live">Live MongoDB (relief_requests)</option>
            <option value="demo">28-Day Sample Dataset (ML Demo)</option>
          </select>
        </div>

        <div className={styles.filterGroup}>
          <label htmlFor="forecast-history" className={styles.filterLabel}>
            Historical window
          </label>
          <select
            id="forecast-history"
            value={historyDays}
            onChange={(e) => setHistoryDays(e.target.value)}
            className={styles.select}
          >
            {HISTORY_WINDOW_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className={styles.filterGroup}>
          <label htmlFor="forecast-category" className={styles.filterLabel}>
            Chart category
          </label>
          <select
            id="forecast-category"
            value={selectedCategory}
            onChange={(e) => setSelectedCategory(e.target.value)}
            className={styles.select}
          >
            {CATEGORY_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>
      </section>

      {isLoading ? (
        <LoadingState message="Aggregating historical demand and evaluating forecasting models..." />
      ) : loadError ? (
        <ErrorState
          title="Unable to Load Demand Forecast"
          message={loadError}
          actionLabel="Retry"
          onRetry={() => loadAnalytics({ refresh: true })}
        />
      ) : summaryData && forecastData ? (
        <>
          <section
            className={workspace.metricsGrid}
            aria-label="Forecast overview"
          >
            <MetricCard
              label="7-Day Forecast Period"
              value={`${formatDate(summaryData.forecast_period_start)} – ${formatDate(
                summaryData.forecast_period_end
              )}`}
              caption={`Generated ${formatDateTime(summaryData.generated_at)}`}
              tag={sourceTag}
            />
            <MetricCard
              label="Total 7-Day Predicted Demand"
              value={
                summaryData.overall_reliability === "insufficient"
                  ? "Insufficient Data"
                  : `${summaryData.total_predicted_demand.toLocaleString()} units`
              }
              caption={`Historical total: ${summaryData.total_historical_demand.toLocaleString()} units`}
              tag={sourceTag}
            />
            <MetricCard
              label="Increasing Demand"
              value={increasingLabel}
              caption="Categories >= +15% over prior window"
              tag={sourceTag}
            />
            <MetricCard
              label="Insufficient Data Categories"
              value={`${attentionCount} / ${categories.length}`}
              caption={`Overall reliability: ${summaryData.overall_reliability.toUpperCase()}`}
              tag={sourceTag}
            />
          </section>

          <div className={styles.sufficiencyStrip}>
            <div className={styles.sufficiencyMeta}>
              <StatusBadge status={summaryData.overall_reliability} />
              <span>{summaryData.data_sufficiency_summary}</span>
            </div>
            {forecastData.cached ? (
              <span className={styles.cacheTag}>Cached</span>
            ) : null}
          </div>

          {activeCategoryForecast ? (
            <div className={styles.chartSection}>
              {activeCategoryForecast.data_sufficiency ===
              "insufficient_data" ? (
                <div className={styles.limitedBanner} role="note">
                  <strong>Limited Historical Data:</strong>{" "}
                  {activeCategoryForecast.explanation}
                </div>
              ) : null}

              <DemandForecastChart
                title={`${formatCategory(
                  activeCategoryForecast.category
                )} — Historical & 7-Day Forecast`}
                subtitle={`Method: ${
                  METHOD_LABELS[activeCategoryForecast.forecasting_method] ||
                  activeCategoryForecast.forecasting_method
                } · Daily average: ${activeCategoryForecast.historical_average} units/day`}
                tagLabel={
                  activeCategoryForecast.data_sufficiency === "insufficient_data"
                    ? "Insufficient Data"
                    : isDemo
                    ? "Sample Model Output"
                    : "Live Forecast"
                }
                historySeries={activeCategoryForecast.daily_history}
                forecastSeries={activeCategoryForecast.forecast_days}
              />

              <section
                className={styles.explanationCard}
                aria-label="Forecast explanation"
              >
                <div className={styles.explanationHeader}>
                  <div>
                    <h3 className={workspace.sectionTitle}>
                      Model Explanation &amp; Validation —{" "}
                      {formatCategory(activeCategoryForecast.category)}
                    </h3>
                    <p className={workspace.sectionSubtitle}>
                      {activeCategoryForecast.trend_explanation}
                    </p>
                  </div>
                  <StatusBadge status={activeCategoryForecast.reliability} />
                </div>

                <p className={styles.explanationBody}>
                  {activeCategoryForecast.explanation}
                </p>

                {activeCategoryForecast.evaluation_metrics ? (
                  <dl className={styles.metricsRow}>
                    <div className={styles.metricCell}>
                      <dt>Chronological Validation Split</dt>
                      <dd>
                        {activeCategoryForecast.evaluation_metrics.validation_days}{" "}
                        holdout days
                      </dd>
                    </div>
                    <div className={styles.metricCell}>
                      <dt>Random Forest (MAE / RMSE)</dt>
                      <dd>
                        {activeCategoryForecast.evaluation_metrics.ml_mae} /{" "}
                        {activeCategoryForecast.evaluation_metrics.ml_rmse}
                      </dd>
                    </div>
                    <div className={styles.metricCell}>
                      <dt>Baseline (MAE / RMSE)</dt>
                      <dd>
                        {activeCategoryForecast.evaluation_metrics.baseline_mae}{" "}
                        /{" "}
                        {activeCategoryForecast.evaluation_metrics.baseline_rmse}
                      </dd>
                    </div>
                  </dl>
                ) : null}
              </section>
            </div>
          ) : null}

          <section className={styles.tableSection}>
            <div className={workspace.sectionHeader}>
              <div>
                <h3 className={workspace.sectionTitle}>
                  Category Forecast Breakdown
                </h3>
                <p className={workspace.sectionSubtitle}>
                  Click Inspect on any category to view its historical vs.
                  predicted chart and model metrics.
                </p>
              </div>
            </div>

            <DataTable
              columns={breakdownColumns}
              rows={categories}
              rowKey="category"
            />
          </section>

          <section className={styles.tableSection}>
            <div className={workspace.sectionHeader}>
              <div>
                <h3 className={workspace.sectionTitle}>
                  Forecast vs. Available Inventory (Read-Only Comparison)
                </h3>
                <p className={workspace.sectionSubtitle}>
                  Compares 7-day predicted demand against unreserved MongoDB
                  inventory. No stock is reserved or allocated in Part 5.
                </p>
              </div>
            </div>

            <DataTable
              columns={comparisonColumns}
              rows={inventoryComparisonRows}
              rowKey="category"
            />
          </section>
        </>
      ) : null}
    </div>
  );
}
