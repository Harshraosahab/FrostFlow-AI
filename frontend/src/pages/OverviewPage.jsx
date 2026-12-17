import { useMemo } from "react";
import { Link } from "react-router-dom";
import { DataTable } from "../components/DataTable";
import { DemoNotice } from "../components/DemoNotice";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { PriorityBadge } from "../components/PriorityBadge";
import { StatusBadge } from "../components/StatusBadge";
import { DemandTrendChart } from "../components/charts/DemandTrendChart";
import { PriorityBreakdownChart } from "../components/charts/PriorityBreakdownChart";
import { useDemoOperations } from "../context/DemoOperationsContext";
import { DEMO_DEMAND_TREND_SERIES, PRIORITY_LEVELS } from "../data/demoData";
import { CONNECTION_STATES } from "../hooks/useBackendHealth";
import workspace from "../styles/Workspace.module.css";
import styles from "./OverviewPage.module.css";

const SUMMARY_CATEGORIES = [
  "Blankets",
  "Food Kits",
  "Winter Clothing",
  "Medical Kits",
];

const RECENT_COLUMNS = [
  {
    key: "id",
    header: "Request ID",
    render: (row) => <span className={workspace.monoId}>{row.id}</span>,
  },
  { key: "category", header: "Relief Category" },
  { key: "location", header: "Location" },
  {
    key: "priority",
    header: "Priority",
    render: (row) => <PriorityBadge priority={row.priority} />,
  },
  {
    key: "status",
    header: "Status",
    render: (row) => <StatusBadge status={row.status} />,
  },
  { key: "date", header: "Date" },
];

export function OverviewPage({ backendHealth }) {
  const { requests, inventory } = useDemoOperations();

  const metrics = useMemo(() => {
    const totalRequests = requests.length;
    const pendingRequests = requests.filter(
      (req) => req.status === "Pending"
    ).length;
    const highPriorityRequests = requests.filter(
      (req) => req.priority === "Critical" || req.priority === "High"
    ).length;
    const availableUnits = inventory.reduce(
      (sum, item) => sum + item.availableQuantity,
      0
    );

    return {
      totalRequests,
      pendingRequests,
      highPriorityRequests,
      availableUnits,
    };
  }, [requests, inventory]);

  const priorityBreakdown = useMemo(
    () =>
      PRIORITY_LEVELS.map((level) => ({
        label: level,
        count: requests.filter((req) => req.priority === level).length,
      })),
    [requests]
  );

  const recentRequests = useMemo(() => requests.slice(0, 5), [requests]);

  const inventorySummary = useMemo(
    () =>
      SUMMARY_CATEGORIES.map((category) => {
        const items = inventory.filter((item) => item.category === category);
        const available = items.reduce(
          (sum, item) => sum + item.availableQuantity,
          0
        );
        const reserved = items.reduce(
          (sum, item) => sum + item.reservedQuantity,
          0
        );
        const unit = items[0]?.unit || "units";
        const status =
          items.some((i) => i.stockStatus === "Critical")
            ? "Critical"
            : items.some((i) => i.stockStatus === "Low Stock")
            ? "Low Stock"
            : "Healthy";

        return { category, available, reserved, unit, status };
      }),
    [inventory]
  );

  return (
    <div className={workspace.page}>
      <section className={workspace.pageHeader} aria-labelledby="welcome-heading">
        <div>
          <h2 id="welcome-heading" className={workspace.heading}>
            Winter Relief Operations
          </h2>
          <p className={workspace.subheading}>
            Monitor relief demand, track essential supplies, and coordinate
            resource distribution.
          </p>
        </div>

        <div className={styles.healthPill}>
          <span className={styles.healthLabel}>API Health:</span>
          <StatusBadge status={backendHealth.status} />
        </div>
      </section>

      <DemoNotice
        title="Demonstration Mode"
        message="Operational metrics, charts, requests, and inventory figures shown across this workspace are fictional sample data for Part 2 UI verification. Only backend health status reflects a live API call."
      />

      {backendHealth.status === CONNECTION_STATES.CHECKING ? (
        <LoadingState
          message={`Checking backend health at ${backendHealth.apiBaseUrl}/api/health...`}
        />
      ) : null}

      {backendHealth.status === CONNECTION_STATES.UNAVAILABLE ? (
        <ErrorState
          title="Backend API Disconnected"
          message={backendHealth.errorMessage}
          actionLabel="Retry health check"
          onRetry={backendHealth.checkHealth}
        />
      ) : null}

      <section className={workspace.metricsGrid} aria-label="Summary metrics">
        <MetricCard
          label="Total Relief Requests"
          value={metrics.totalRequests}
          caption="Active and historical sample requests"
        />
        <MetricCard
          label="Pending Requests"
          value={metrics.pendingRequests}
          caption="Awaiting review or allocation"
        />
        <MetricCard
          label="Available Inventory"
          value={metrics.availableUnits.toLocaleString()}
          caption="Combined units across sample depots"
        />
        <MetricCard
          label="High-Priority Requests"
          value={metrics.highPriorityRequests}
          caption="Critical and High urgency cases"
        />
      </section>

      <section className={styles.chartsGrid} aria-label="Demand and priority overview">
        <DemandTrendChart
          title="Demand Overview"
          subtitle="7-day sample relief request volume across winter sectors"
          data={DEMO_DEMAND_TREND_SERIES["7d"]}
        />
        <PriorityBreakdownChart
          title="Priority Distribution"
          subtitle="Share of sample requests by urgency level"
          items={priorityBreakdown}
        />
      </section>

      <section className={styles.lowerGrid}>
        <div className={styles.recentSection}>
          <div className={workspace.sectionHeader}>
            <div>
              <h3 className={workspace.sectionTitle}>Recent Relief Requests</h3>
              <p className={workspace.sectionSubtitle}>
                Latest demonstration requests in the intake queue
              </p>
            </div>
            <Link to="/requests" className={workspace.sectionLink}>
              View all requests
            </Link>
          </div>

          <DataTable columns={RECENT_COLUMNS} rows={recentRequests} />
        </div>

        <aside className={styles.inventoryCard} aria-labelledby="inv-summary-heading">
          <div className={styles.inventoryHeader}>
            <div>
              <h3 id="inv-summary-heading" className={workspace.sectionTitle}>
                Inventory Summary
              </h3>
              <p className={workspace.sectionSubtitle}>
                Sample stock levels for core winter supplies
              </p>
            </div>
            <span className={styles.sampleBadge}>Sample Data</span>
          </div>

          <ul className={styles.inventoryList}>
            {inventorySummary.map((item) => (
              <li key={item.category} className={styles.inventoryRow}>
                <div>
                  <div className={styles.inventoryName}>{item.category}</div>
                  <div className={styles.inventoryMeta}>
                    {item.reserved.toLocaleString()} {item.unit} reserved
                  </div>
                </div>
                <div className={styles.inventoryRight}>
                  <span className={styles.inventoryQty}>
                    {item.available.toLocaleString()} {item.unit}
                  </span>
                  <StatusBadge status={item.status} />
                </div>
              </li>
            ))}
          </ul>

          <div className={styles.inventoryFooter}>
            <Link to="/inventory" className={workspace.sectionLink}>
              Open Inventory Management
            </Link>
          </div>
        </aside>
      </section>
    </div>
  );
}
