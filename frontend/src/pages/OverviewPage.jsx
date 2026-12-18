import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { DataTable } from "../components/DataTable";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { PriorityBadge } from "../components/PriorityBadge";
import { StatusBadge } from "../components/StatusBadge";
import { DemandTrendChart } from "../components/charts/DemandTrendChart";
import { PriorityBreakdownChart } from "../components/charts/PriorityBreakdownChart";
import {
  CATEGORY_OPTIONS,
  PRIORITY_OPTIONS,
  formatCategory,
  formatDate,
  shortId,
} from "../data/constants";
import { DEMO_DEMAND_TREND_SERIES } from "../data/demoData";
import { CONNECTION_STATES } from "../hooks/useBackendHealth";
import { fetchInventory } from "../services/inventoryService";
import { fetchRequests } from "../services/requestsService";
import workspace from "../styles/Workspace.module.css";
import styles from "./OverviewPage.module.css";

const RECENT_COLUMNS = [
  {
    key: "id",
    header: "Request ID",
    render: (row) => (
      <span className={workspace.monoId} title={row.id}>
        {shortId(row.id)}
      </span>
    ),
  },
  {
    key: "category",
    header: "Relief Category",
    render: (row) => formatCategory(row.category),
  },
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
  {
    key: "created_at",
    header: "Date",
    render: (row) => formatDate(row.created_at),
  },
];

export function OverviewPage({ backendHealth }) {
  const [requests, setRequests] = useState([]);
  const [totalRequests, setTotalRequests] = useState(0);
  const [inventory, setInventory] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const loadDashboardData = useCallback(async (signal) => {
    setIsLoading(true);
    setLoadError(null);
    try {
      const [reqPayload, invPayload] = await Promise.all([
        fetchRequests({ limit: 100, offset: 0 }, { signal }),
        fetchInventory({ limit: 100, offset: 0 }, { signal }),
      ]);
      setRequests(reqPayload.items || []);
      setTotalRequests(reqPayload.total ?? (reqPayload.items || []).length);
      setInventory(invPayload.items || []);
    } catch (error) {
      if (error.code === "request_aborted") {
        return;
      }
      setLoadError(error.message || "Failed to load operational data from backend.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadDashboardData(controller.signal);
    return () => controller.abort();
  }, [loadDashboardData]);

  const metrics = useMemo(() => {
    const pendingRequests = requests.filter(
      (req) => req.status === "pending"
    ).length;
    const highPriorityRequests = requests.filter(
      (req) => req.priority === "critical" || req.priority === "high"
    ).length;
    const unreservedUnits = inventory.reduce(
      (sum, item) => sum + (item.unreserved_quantity ?? 0),
      0
    );

    return {
      totalRequests,
      pendingRequests,
      highPriorityRequests,
      unreservedUnits,
    };
  }, [requests, totalRequests, inventory]);

  const priorityBreakdown = useMemo(
    () =>
      PRIORITY_OPTIONS.map((opt) => ({
        label: opt.label,
        count: requests.filter((req) => req.priority === opt.value).length,
      })),
    [requests]
  );

  const recentRequests = useMemo(() => requests.slice(0, 5), [requests]);

  const inventorySummary = useMemo(
    () =>
      CATEGORY_OPTIONS.slice(0, 4).map((cat) => {
        const items = inventory.filter((item) => item.category === cat.value);
        const unreserved = items.reduce(
          (sum, item) => sum + (item.unreserved_quantity ?? 0),
          0
        );
        const reserved = items.reduce(
          (sum, item) => sum + (item.reserved_quantity ?? 0),
          0
        );
        const unit = items[0]?.unit || "units";
        const status =
          items.length === 0
            ? "out_of_stock"
            : items.some((i) => i.stock_status === "out_of_stock")
            ? "out_of_stock"
            : items.some((i) => i.stock_status === "low_stock")
            ? "low_stock"
            : "in_stock";

        return {
          key: cat.value,
          category: cat.label,
          unreserved,
          reserved,
          unit,
          status,
          hasItems: items.length > 0,
        };
      }),
    [inventory]
  );

  const dbStatus = backendHealth.healthData?.database;
  const healthBadgeStatus =
    backendHealth.status === CONNECTION_STATES.CONNECTED &&
    dbStatus === "disconnected"
      ? "degraded"
      : backendHealth.status;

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
          <span className={styles.healthLabel}>API &amp; DB:</span>
          <StatusBadge status={healthBadgeStatus} />
        </div>
      </section>

      {backendHealth.status === CONNECTION_STATES.UNAVAILABLE ? (
        <ErrorState
          title="Backend API Disconnected"
          message={backendHealth.errorMessage}
          actionLabel="Retry health check"
          onRetry={() => {
            backendHealth.checkHealth();
            loadDashboardData();
          }}
        />
      ) : dbStatus === "disconnected" ? (
        <ErrorState
          title="MongoDB Disconnected"
          message="FastAPI is running, but MongoDB could not be reached. Verify MONGODB_URI and ensure MongoDB is running."
          actionLabel="Retry connection"
          onRetry={() => {
            backendHealth.checkHealth();
            loadDashboardData();
          }}
        />
      ) : null}

      {isLoading ? (
        <LoadingState message="Loading relief requests and inventory from MongoDB..." />
      ) : loadError ? (
        <ErrorState
          title="Failed to Load Dashboard Data"
          message={loadError}
          actionLabel="Retry"
          onRetry={() => loadDashboardData()}
        />
      ) : null}

      <section className={workspace.metricsGrid} aria-label="Summary metrics">
        <MetricCard
          label="Total Relief Requests"
          value={metrics.totalRequests}
          caption="Stored in MongoDB relief_requests"
          tag="Live DB"
        />
        <MetricCard
          label="Pending Requests"
          value={metrics.pendingRequests}
          caption="Requests with pending status"
          tag="Live DB"
        />
        <MetricCard
          label="Unreserved Inventory"
          value={metrics.unreservedUnits.toLocaleString()}
          caption="Physical minus reserved stock"
          tag="Live DB"
        />
        <MetricCard
          label="High-Priority Requests"
          value={metrics.highPriorityRequests}
          caption="Critical and High urgency cases"
          tag="Live DB"
        />
      </section>

      <section className={styles.chartsGrid} aria-label="Demand and priority overview">
        <DemandTrendChart
          title="Demand Overview (Sample Forecast Preview)"
          subtitle="Sample 7-day preview series; open Demand Analytics for live ML forecasts"
          data={DEMO_DEMAND_TREND_SERIES["7d"]}
        />
        <PriorityBreakdownChart
          title="Priority Distribution"
          subtitle="Breakdown across stored relief requests"
          tag="Live DB"
          items={priorityBreakdown}
        />
      </section>

      <section className={styles.lowerGrid}>
        <div className={styles.recentSection}>
          <div className={workspace.sectionHeader}>
            <div>
              <h3 className={workspace.sectionTitle}>Recent Relief Requests</h3>
              <p className={workspace.sectionSubtitle}>
                Latest requests retrieved from MongoDB
              </p>
            </div>
            <Link to="/requests" className={workspace.sectionLink}>
              View all requests
            </Link>
          </div>

          <DataTable
            columns={RECENT_COLUMNS}
            rows={recentRequests}
            emptyTitle="No relief requests recorded yet"
            emptyDescription="Create your first relief request on the Relief Requests page to populate the live queue."
          />
        </div>

        <aside className={styles.inventoryCard} aria-labelledby="inv-summary-heading">
          <div className={styles.inventoryHeader}>
            <div>
              <h3 id="inv-summary-heading" className={workspace.sectionTitle}>
                Inventory Summary
              </h3>
              <p className={workspace.sectionSubtitle}>
                Unreserved stock by core supply category
              </p>
            </div>
            <span className={styles.sampleBadge}>Live DB</span>
          </div>

          <ul className={styles.inventoryList}>
            {inventorySummary.map((item) => (
              <li key={item.key} className={styles.inventoryRow}>
                <div>
                  <div className={styles.inventoryName}>{item.category}</div>
                  <div className={styles.inventoryMeta}>
                    {item.reserved.toLocaleString()} {item.unit} reserved
                  </div>
                </div>
                <div className={styles.inventoryRight}>
                  <span className={styles.inventoryQty}>
                    {item.unreserved.toLocaleString()} {item.unit}
                  </span>
                  {item.hasItems ? (
                    <StatusBadge status={item.status} />
                  ) : (
                    <span className={styles.inventoryMeta}>No stock items</span>
                  )}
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
