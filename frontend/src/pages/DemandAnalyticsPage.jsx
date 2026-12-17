import { useCallback, useEffect, useMemo, useState } from "react";
import { DataTable } from "../components/DataTable";
import { DemoNotice } from "../components/DemoNotice";
import { ErrorState } from "../components/ErrorState";
import { FilterDropdown } from "../components/FilterDropdown";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { CategoryBreakdownChart } from "../components/charts/CategoryBreakdownChart";
import { DemandTrendChart } from "../components/charts/DemandTrendChart";
import { PriorityBreakdownChart } from "../components/charts/PriorityBreakdownChart";
import { CATEGORY_OPTIONS, PRIORITY_OPTIONS } from "../data/constants";
import {
  DEMO_DEMAND_TREND_SERIES,
  DEMO_LOCATION_DEMAND,
} from "../data/demoData";
import { fetchRequests } from "../services/requestsService";
import workspace from "../styles/Workspace.module.css";
import styles from "./DemandAnalyticsPage.module.css";

const DATE_RANGE_OPTIONS = [
  { value: "7d", label: "Last 7 days" },
  { value: "14d", label: "Last 14 days" },
  { value: "30d", label: "Last 30 days" },
];

const DATE_RANGE_FACTORS = {
  "7d": 1,
  "14d": 1.85,
  "30d": 3.4,
};

const LOCATION_COLUMNS = [
  { key: "location", header: "Location (Sample)" },
  {
    key: "requests",
    header: "Sample Requests",
    align: "right",
    render: (row) => (
      <span className={workspace.numeric}>{row.requests}</span>
    ),
  },
  {
    key: "totalUnits",
    header: "Sample Units",
    align: "right",
    render: (row) => (
      <span className={workspace.numeric}>
        {row.totalUnits.toLocaleString()}
      </span>
    ),
  },
  { key: "primaryCategory", header: "Primary Category" },
  {
    key: "criticalShare",
    header: "Critical Share",
    align: "right",
    render: (row) => (
      <span className={workspace.numeric}>{row.criticalShare}</span>
    ),
  },
];

export function DemandAnalyticsPage() {
  const [liveRequests, setLiveRequests] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const [dateRange, setDateRange] = useState("7d");
  const [categoryFilter, setCategoryFilter] = useState("ALL");

  const loadRequests = useCallback(async (signal) => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const payload = await fetchRequests({ limit: 100, offset: 0 }, { signal });
      setLiveRequests(payload.items || []);
    } catch (error) {
      if (error.code === "request_aborted") {
        return;
      }
      setLoadError(error.message || "Unable to load request breakdown.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadRequests(controller.signal);
    return () => controller.abort();
  }, [loadRequests]);

  const filteredRequests = useMemo(
    () =>
      categoryFilter === "ALL"
        ? liveRequests
        : liveRequests.filter((req) => req.category === categoryFilter),
    [liveRequests, categoryFilter]
  );

  const trendSeries = useMemo(() => {
    const baseSeries =
      DEMO_DEMAND_TREND_SERIES[dateRange] || DEMO_DEMAND_TREND_SERIES["7d"];
    return baseSeries;
  }, [dateRange]);

  const categoryBreakdown = useMemo(
    () =>
      CATEGORY_OPTIONS.map((cat) => {
        const matching = liveRequests.filter(
          (req) => req.category === cat.value
        );
        const units = matching.reduce((sum, req) => sum + req.quantity, 0);
        return {
          category: cat.label,
          requests: matching.length,
          units,
        };
      }),
    [liveRequests]
  );

  const priorityBreakdown = useMemo(
    () =>
      PRIORITY_OPTIONS.map((opt) => ({
        label: opt.label,
        count: filteredRequests.filter((req) => req.priority === opt.value)
          .length,
      })),
    [filteredRequests]
  );

  const locationSummary = useMemo(() => {
    const factor = DATE_RANGE_FACTORS[dateRange] || 1;
    const selectedLabel =
      CATEGORY_OPTIONS.find((opt) => opt.value === categoryFilter)?.label || "";
    return DEMO_LOCATION_DEMAND.filter(
      (loc) =>
        categoryFilter === "ALL" ||
        loc.primaryCategory.toLowerCase().includes(selectedLabel.toLowerCase())
    ).map((loc) => ({
      ...loc,
      requests: Math.round(loc.requests * factor),
      totalUnits: Math.round(loc.totalUnits * factor),
    }));
  }, [dateRange, categoryFilter]);

  const summaryStats = useMemo(() => {
    const totalTrendRequests = trendSeries.reduce(
      (sum, item) => sum + item.requests,
      0
    );
    const totalTrendUnits = trendSeries.reduce(
      (sum, item) => sum + item.units,
      0
    );
    const liveUnits = filteredRequests.reduce(
      (sum, req) => sum + req.quantity,
      0
    );
    return {
      liveRequestCount: filteredRequests.length,
      liveUnits,
      totalTrendRequests,
      totalTrendUnits,
    };
  }, [trendSeries, filteredRequests]);

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h2 className={workspace.heading}>Demand Analytics</h2>
          <p className={workspace.subheading}>
            Inspect live request category/priority distributions alongside
            sample historical demand trends.
          </p>
        </div>
      </div>

      <DemoNotice
        title="Sample Forecast & Trend Analytics"
        message="Category and priority distributions reflect live MongoDB requests. Time-series demand trends and regional summary tables remain static sample data—predictive ML forecasting will be implemented in Part 5."
      />

      {isLoading ? (
        <LoadingState message="Loading live request distributions..." />
      ) : loadError ? (
        <ErrorState
          title="Unable to Load Live Request Distributions"
          message={loadError}
          actionLabel="Retry"
          onRetry={() => loadRequests()}
        />
      ) : null}

      <section className={workspace.filterPanel} aria-label="Analytics filters">
        <div className={styles.filterGroup}>
          <label htmlFor="analytics-date-range" className={styles.filterLabel}>
            Sample trend window
          </label>
          <select
            id="analytics-date-range"
            value={dateRange}
            onChange={(event) => setDateRange(event.target.value)}
            className={styles.select}
          >
            {DATE_RANGE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <FilterDropdown
          id="analytics-category"
          label="Category focus"
          value={categoryFilter}
          onChange={setCategoryFilter}
          options={CATEGORY_OPTIONS}
          allLabel="All categories"
        />

        {categoryFilter !== "ALL" || dateRange !== "7d" ? (
          <button
            type="button"
            onClick={() => {
              setDateRange("7d");
              setCategoryFilter("ALL");
            }}
            className={workspace.secondaryButton}
          >
            Reset filters
          </button>
        ) : null}
      </section>

      <section className={workspace.metricsGrid} aria-label="Analytics summary">
        <MetricCard
          label="Stored Requests (Filtered)"
          value={summaryStats.liveRequestCount}
          caption="Live count from MongoDB"
          tag="Live DB"
        />
        <MetricCard
          label="Stored Requested Units"
          value={summaryStats.liveUnits.toLocaleString()}
          caption="Combined quantity in active filter"
          tag="Live DB"
        />
        <MetricCard
          label="Sample Window Requests"
          value={summaryStats.totalTrendRequests}
          caption="Sample baseline series total"
          tag="Sample Data"
        />
        <MetricCard
          label="Sample Window Units"
          value={summaryStats.totalTrendUnits.toLocaleString()}
          caption="Sample baseline units total"
          tag="Sample Data"
        />
      </section>

      <DemandTrendChart
        title={`Demand Trend Baseline (${
          DATE_RANGE_OPTIONS.find((o) => o.value === dateRange)?.label || ""
        })`}
        subtitle="Sample baseline data awaiting Part 5 scikit-learn forecasting"
        data={trendSeries}
      />

      <section className={styles.twoColumnCharts}>
        <CategoryBreakdownChart
          title="Relief Category Distribution"
          subtitle="Total requested units by category from MongoDB"
          tag="Live DB"
          items={categoryBreakdown}
        />
        <PriorityBreakdownChart
          title="Priority Distribution"
          subtitle={
            categoryFilter === "ALL"
              ? "Urgency breakdown across stored requests"
              : "Urgency breakdown for selected category"
          }
          tag="Live DB"
          items={priorityBreakdown}
        />
      </section>

      <section className={styles.locationSection}>
        <div className={workspace.sectionHeader}>
          <div>
            <h3 className={workspace.sectionTitle}>
              Location-Wise Demand Summary (Sample Data)
            </h3>
            <p className={workspace.sectionSubtitle}>
              Sample regional overview scaled to selected trend window
            </p>
          </div>
        </div>

        <DataTable
          columns={LOCATION_COLUMNS}
          rows={locationSummary}
          emptyTitle="No sample regional summary matches selected category"
          emptyDescription="Choose All categories to inspect the sample regional demand table."
          emptyActionLabel="Show all categories"
          onEmptyAction={() => setCategoryFilter("ALL")}
        />
      </section>
    </div>
  );
}
