import { useCallback, useEffect, useMemo, useState } from "react";
import { DataTable } from "../components/DataTable";
import { ErrorState } from "../components/ErrorState";
import { FilterDropdown } from "../components/FilterDropdown";
import { RefreshIcon } from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { Modal } from "../components/Modal";
import { PriorityBadge } from "../components/PriorityBadge";
import { SearchBar } from "../components/SearchBar";
import { StatusBadge } from "../components/StatusBadge";
import {
  ALLOCATION_STATUS_OPTIONS,
  PRIORITY_OPTIONS,
  RECOMMENDATION_OUTCOME_OPTIONS,
  formatCategory,
  formatDateTime,
  shortId,
} from "../data/constants";
import {
  commitAllocation,
  fetchAllocations,
  recommendAllocations,
  releaseAllocation,
} from "../services/allocationsService";
import { fetchInventory } from "../services/inventoryService";
import workspace from "../styles/Workspace.module.css";
import styles from "./ResourceAllocationPage.module.css";

function generateIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `alloc-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function formatWaitingTime(hours) {
  if (hours === undefined || hours === null) {
    return "—";
  }
  if (hours < 1) {
    return `${Math.max(1, Math.round(hours * 60))}m`;
  }
  if (hours < 48) {
    return `${hours.toFixed(1)}h`;
  }
  return `${(hours / 24).toFixed(1)}d`;
}

export function ResourceAllocationPage() {
  const [recommendData, setRecommendData] = useState(null);
  const [allocations, setAllocations] = useState([]);
  const [inventoryList, setInventoryList] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [outcomeFilter, setOutcomeFilter] = useState("ALL");
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [historyStatusFilter, setHistoryStatusFilter] = useState("ALL");

  const [detailItem, setDetailItem] = useState(null);

  const [confirmTarget, setConfirmTarget] = useState(null);
  const [commitKey, setCommitKey] = useState(null);
  const [isCommitting, setIsCommitting] = useState(false);
  const [commitError, setCommitError] = useState("");

  const [releaseTarget, setReleaseTarget] = useState(null);
  const [isReleasing, setIsReleasing] = useState(false);
  const [releaseError, setReleaseError] = useState("");

  const [successMessage, setSuccessMessage] = useState("");

  const loadWorkspace = useCallback(
    async (signal) => {
      setIsLoading(true);
      setLoadError(null);
      try {
        const [recPayload, allocPayload, invPayload] = await Promise.all([
          recommendAllocations({}, { signal }),
          fetchAllocations(
            {
              status: historyStatusFilter,
              limit: 50,
              offset: 0,
            },
            { signal }
          ),
          fetchInventory({ limit: 100, offset: 0 }, { signal }),
        ]);

        setRecommendData(recPayload);
        setAllocations(allocPayload.items || []);
        setInventoryList(invPayload.items || []);
      } catch (error) {
        if (error.code === "request_aborted") {
          return;
        }
        setLoadError(
          error.message || "Unable to load allocation recommendations and history."
        );
      } finally {
        setIsLoading(false);
      }
    },
    [historyStatusFilter]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadWorkspace(controller.signal);
    return () => controller.abort();
  }, [loadWorkspace]);

  const inventoryMap = useMemo(
    () => Object.fromEntries(inventoryList.map((item) => [item.id, item])),
    [inventoryList]
  );

  const recommendations = recommendData?.recommendations || [];

  const filteredRecommendations = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return recommendations.filter((item) => {
      const matchesQuery =
        !q ||
        item.request_id.toLowerCase().includes(q) ||
        item.requester_name.toLowerCase().includes(q) ||
        item.request_location.toLowerCase().includes(q) ||
        (item.matching_inventory_name || "").toLowerCase().includes(q);

      const matchesOutcome =
        outcomeFilter === "ALL" || item.allocation_status === outcomeFilter;
      const matchesPriority =
        priorityFilter === "ALL" || item.priority === priorityFilter;

      return matchesQuery && matchesOutcome && matchesPriority;
    });
  }, [recommendations, searchQuery, outcomeFilter, priorityFilter]);

  const reservedAllocationsCount = useMemo(
    () => allocations.filter((item) => item.status === "reserved").length,
    [allocations]
  );

  const hasRecFilters =
    Boolean(searchQuery.trim()) ||
    outcomeFilter !== "ALL" ||
    priorityFilter !== "ALL";

  const resetRecFilters = () => {
    setSearchQuery("");
    setOutcomeFilter("ALL");
    setPriorityFilter("ALL");
  };

  const openConfirmModal = (recommendation) => {
    setDetailItem(null);
    setConfirmTarget(recommendation);
    setCommitKey(generateIdempotencyKey());
    setCommitError("");
  };

  const closeConfirmModal = () => {
    if (isCommitting) {
      return;
    }
    setConfirmTarget(null);
    setCommitKey(null);
    setCommitError("");
  };

  const handleConfirmAllocation = async () => {
    if (!confirmTarget || !confirmTarget.matching_inventory_id) {
      return;
    }
    setIsCommitting(true);
    setCommitError("");
    try {
      const response = await commitAllocation(
        {
          request_id: confirmTarget.request_id,
          inventory_id: confirmTarget.matching_inventory_id,
          allocated_quantity: confirmTarget.recommended_quantity,
          confirm: true,
        },
        commitKey
      );
      setSuccessMessage(
        `Reserved ${response.allocation.allocated_quantity.toLocaleString()} ${confirmTarget.unit} from "${confirmTarget.matching_inventory_name}" for request ${shortId(confirmTarget.request_id)} (Allocation ${shortId(response.allocation.id)}). Remaining unreserved stock: ${response.inventory_unreserved_quantity.toLocaleString()}.`
      );
      setConfirmTarget(null);
      setCommitKey(null);
      await loadWorkspace();
    } catch (error) {
      setCommitError(error.message || "Failed to confirm allocation.");
    } finally {
      setIsCommitting(false);
    }
  };

  const openReleaseModal = (allocation) => {
    setReleaseTarget(allocation);
    setReleaseError("");
  };

  const closeReleaseModal = () => {
    if (isReleasing) {
      return;
    }
    setReleaseTarget(null);
    setReleaseError("");
  };

  const handleConfirmRelease = async () => {
    if (!releaseTarget) {
      return;
    }
    setIsReleasing(true);
    setReleaseError("");
    try {
      const response = await releaseAllocation(releaseTarget.id);
      setSuccessMessage(
        `Released ${response.released_quantity.toLocaleString()} units from allocation ${shortId(response.allocation.id)}. Inventory unreserved stock is now ${response.inventory_unreserved_quantity.toLocaleString()}.`
      );
      setReleaseTarget(null);
      await loadWorkspace();
    } catch (error) {
      setReleaseError(error.message || "Failed to release allocation.");
    } finally {
      setIsReleasing(false);
    }
  };

  const recommendationColumns = [
    {
      key: "request_id",
      header: "Request",
      render: (row) => (
        <div>
          <span className={workspace.monoId} title={row.request_id}>
            {shortId(row.request_id)}
          </span>
          <div className={styles.subText}>{row.request_location}</div>
        </div>
      ),
    },
    {
      key: "category",
      header: "Category",
      render: (row) => formatCategory(row.category),
    },
    {
      key: "requested_quantity",
      header: "Requested",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.requested_quantity.toLocaleString()} {row.unit}
        </span>
      ),
    },
    {
      key: "priority",
      header: "Priority",
      render: (row) => <PriorityBadge priority={row.priority} />,
    },
    {
      key: "waiting_hours",
      header: "Waiting",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {formatWaitingTime(row.waiting_hours)}
        </span>
      ),
    },
    {
      key: "matching_inventory_name",
      header: "Matching Inventory",
      render: (row) =>
        row.matching_inventory_name ? (
          <div>
            <div style={{ fontWeight: 500 }}>{row.matching_inventory_name}</div>
            <div className={styles.subText}>
              {row.matching_inventory_location}
            </div>
          </div>
        ) : (
          <span className={styles.mutedText}>No matching stock</span>
        ),
    },
    {
      key: "available_unreserved_quantity",
      header: "Available",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {(row.available_unreserved_quantity ?? 0).toLocaleString()}
        </span>
      ),
    },
    {
      key: "score",
      header: "Score",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric} style={{ fontWeight: 600 }}>
          {row.score.toFixed(1)}
        </span>
      ),
    },
    {
      key: "allocation_status",
      header: "Status",
      render: (row) => <StatusBadge status={row.allocation_status} />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (row) => (
        <div className={workspace.rowActions}>
          <button
            type="button"
            onClick={() => setDetailItem(row)}
            className={workspace.tableActionButton}
          >
            Details
          </button>
          {row.allocation_status === "recommended" ? (
            <button
              type="button"
              onClick={() => openConfirmModal(row)}
              className={styles.allocateButton}
            >
              Allocate
            </button>
          ) : null}
        </div>
      ),
    },
  ];

  const historyColumns = [
    {
      key: "id",
      header: "Allocation ID",
      render: (row) => (
        <span className={workspace.monoId} title={row.id}>
          {shortId(row.id)}
        </span>
      ),
    },
    {
      key: "request_id",
      header: "Request ID",
      render: (row) => (
        <span className={workspace.monoId} title={row.request_id}>
          {shortId(row.request_id)}
        </span>
      ),
    },
    {
      key: "inventory_id",
      header: "Inventory Item",
      render: (row) => {
        const inv = inventoryMap[row.inventory_id];
        return inv ? (
          <div>
            <div style={{ fontWeight: 500 }}>{inv.item_name}</div>
            <div className={styles.subText}>{inv.location}</div>
          </div>
        ) : (
          <span className={workspace.monoId} title={row.inventory_id}>
            {shortId(row.inventory_id)}
          </span>
        );
      },
    },
    {
      key: "allocated_quantity",
      header: "Reserved Qty",
      align: "right",
      render: (row) => {
        const inv = inventoryMap[row.inventory_id];
        return (
          <span className={workspace.numeric}>
            {row.allocated_quantity.toLocaleString()} {inv?.unit || "units"}
          </span>
        );
      },
    },
    {
      key: "status",
      header: "Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "created_at",
      header: "Created",
      render: (row) => formatDateTime(row.created_at),
    },
    {
      key: "actions",
      header: "Action",
      align: "right",
      render: (row) =>
        row.status === "reserved" ? (
          <button
            type="button"
            onClick={() => openReleaseModal(row)}
            className={workspace.tableDangerButton}
          >
            Release
          </button>
        ) : (
          <span className={styles.mutedText}>—</span>
        ),
    },
  ];

  const remainingAfterCommit =
    confirmTarget && confirmTarget.available_unreserved_quantity !== null
      ? Math.max(
          0,
          confirmTarget.available_unreserved_quantity -
            confirmTarget.recommended_quantity
        )
      : 0;

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h2 className={workspace.heading}>Resource Allocation</h2>
          <p className={workspace.subheading}>
            Review explainable allocation recommendations, explicitly confirm
            stock reservations, and manage allocation releases.
          </p>
        </div>

        <button
          type="button"
          onClick={() => loadWorkspace()}
          disabled={isLoading}
          className={workspace.secondaryButton}
        >
          <RefreshIcon
            size={14}
            className={isLoading ? styles.spinning : ""}
          />
          <span>{isLoading ? "Refreshing..." : "Refresh Recommendations"}</span>
        </button>
      </div>

      {successMessage ? (
        <div className={workspace.successBanner} role="status">
          <span>{successMessage}</span>
          <button
            type="button"
            onClick={() => setSuccessMessage("")}
            className={workspace.dismissLink}
          >
            Dismiss
          </button>
        </div>
      ) : null}

      <section className={workspace.metricsGrid} aria-label="Allocation overview">
        <MetricCard
          label="Eligible Relief Requests"
          value={recommendData?.eligible_count ?? 0}
          caption="Pending or approved requests"
          tag="Live DB"
        />
        <MetricCard
          label="Pending Recommendations"
          value={recommendData?.recommended_count ?? 0}
          caption="Ready for explicit confirmation"
          tag="Live DB"
        />
        <MetricCard
          label="Reserved Allocations"
          value={reservedAllocationsCount}
          caption="Active stock reservations"
          tag="Live DB"
        />
        <MetricCard
          label="Insufficient Inventory"
          value={recommendData?.insufficient_stock_count ?? 0}
          caption="Requests exceeding unreserved stock"
          tag="Live DB"
        />
      </section>

      {isLoading ? (
        <LoadingState message="Evaluating live relief requests against unreserved inventory..." />
      ) : loadError ? (
        <ErrorState
          title="Unable to Load Allocation Engine"
          message={loadError}
          actionLabel="Retry"
          onRetry={() => loadWorkspace()}
        />
      ) : (
        <>
          <section className={styles.sectionBlock}>
            <div className={workspace.sectionHeader}>
              <div>
                <h3 className={workspace.sectionTitle}>
                  Allocation Recommendations (Read-Only Evaluation)
                </h3>
                <p className={workspace.sectionSubtitle}>
                  Scored deterministically by priority, waiting time, and
                  unreserved stock coverage. Recommendations do not reserve
                  stock until explicitly confirmed.
                </p>
              </div>
            </div>

            <div
              className={workspace.filterPanel}
              aria-label="Recommendation filters"
            >
              <SearchBar
                id="rec-search"
                label="Search request, location, or supply"
                value={searchQuery}
                onChange={setSearchQuery}
                placeholder="Search request ID, Ludhiana, Blankets..."
              />

              <FilterDropdown
                id="rec-status-filter"
                label="Allocation status"
                value={outcomeFilter}
                onChange={setOutcomeFilter}
                options={RECOMMENDATION_OUTCOME_OPTIONS}
                allLabel="All outcomes"
              />

              <FilterDropdown
                id="rec-priority-filter"
                label="Priority"
                value={priorityFilter}
                onChange={setPriorityFilter}
                options={PRIORITY_OPTIONS}
                allLabel="All priorities"
              />

              {hasRecFilters ? (
                <button
                  type="button"
                  onClick={resetRecFilters}
                  className={workspace.secondaryButton}
                >
                  Reset filters
                </button>
              ) : null}
            </div>

            <DataTable
              columns={recommendationColumns}
              rows={filteredRecommendations}
              rowKey="request_id"
              emptyTitle={
                hasRecFilters
                  ? "No recommendations match your filters"
                  : "No relief requests available for evaluation"
              }
              emptyDescription={
                hasRecFilters
                  ? "Reset the search or status filters to view evaluated requests."
                  : "Create relief requests and inventory items first to generate allocation recommendations."
              }
              emptyActionLabel={hasRecFilters ? "Reset filters" : undefined}
              onEmptyAction={hasRecFilters ? resetRecFilters : undefined}
            />
          </section>

          <section className={styles.sectionBlock}>
            <div className={workspace.sectionHeader}>
              <div>
                <h3 className={workspace.sectionTitle}>Allocation History</h3>
                <p className={workspace.sectionSubtitle}>
                  Auditable record of reserved, failed, and released stock
                  allocations
                </p>
              </div>
            </div>

            <div className={workspace.filterPanel} aria-label="History filters">
              <FilterDropdown
                id="history-status-filter"
                label="Record status"
                value={historyStatusFilter}
                onChange={setHistoryStatusFilter}
                options={ALLOCATION_STATUS_OPTIONS}
                allLabel="All statuses"
              />

              {historyStatusFilter !== "ALL" ? (
                <button
                  type="button"
                  onClick={() => setHistoryStatusFilter("ALL")}
                  className={workspace.secondaryButton}
                >
                  Reset filter
                </button>
              ) : null}
            </div>

            <DataTable
              columns={historyColumns}
              rows={allocations}
              emptyTitle="No allocation history records"
              emptyDescription="Confirm a recommended allocation above to reserve inventory and create an auditable allocation record."
            />
          </section>
        </>
      )}

      <Modal
        isOpen={Boolean(detailItem)}
        onClose={() => setDetailItem(null)}
        title={
          detailItem
            ? `Recommendation Details · ${shortId(detailItem.request_id)}`
            : "Recommendation Details"
        }
        description="Deterministic score breakdown and inventory eligibility evaluation."
        footer={
          <>
            <button
              type="button"
              onClick={() => setDetailItem(null)}
              className={workspace.secondaryButton}
            >
              Close
            </button>
            {detailItem?.allocation_status === "recommended" ? (
              <button
                type="button"
                onClick={() => openConfirmModal(detailItem)}
                className={workspace.primaryButton}
              >
                Confirm Allocation
              </button>
            ) : null}
          </>
        }
      >
        {detailItem ? (
          <div className={styles.detailStack}>
            <div className={styles.detailBanner}>
              <PriorityBadge priority={detailItem.priority} />
              <StatusBadge status={detailItem.allocation_status} />
              <span className={styles.scoreBadge}>
                Score: {detailItem.score.toFixed(1)} / 100
              </span>
            </div>

            {detailItem.allocation_status !== "recommended" ? (
              <div className={styles.warningBox} role="note">
                {detailItem.explanation}
              </div>
            ) : null}

            <dl className={styles.detailGrid}>
              <div className={styles.detailItem}>
                <dt>Request ID</dt>
                <dd className={workspace.monoId}>{detailItem.request_id}</dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Requester &amp; Location</dt>
                <dd>
                  {detailItem.requester_name} · {detailItem.request_location}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Category &amp; Requested Qty</dt>
                <dd className={workspace.numeric}>
                  {formatCategory(detailItem.category)} ·{" "}
                  {detailItem.requested_quantity.toLocaleString()}{" "}
                  {detailItem.unit}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Waiting Time</dt>
                <dd>{formatWaitingTime(detailItem.waiting_hours)}</dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Matching Inventory</dt>
                <dd>
                  {detailItem.matching_inventory_name
                    ? `${detailItem.matching_inventory_name} (${detailItem.matching_inventory_location})`
                    : "None in category"}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Stock (Physical / Reserved / Available)</dt>
                <dd className={workspace.numeric}>
                  {detailItem.physical_quantity !== null
                    ? `${detailItem.physical_quantity} / ${detailItem.reserved_quantity} / ${detailItem.available_unreserved_quantity}`
                    : "0 / 0 / 0"}
                </dd>
              </div>
            </dl>

            <div className={styles.notesBox}>
              <div className={styles.notesLabel}>Score Breakdown &amp; Rationale</div>
              <p className={styles.notesText}>
                Priority: {detailItem.score_breakdown.priority_score} · Waiting
                Time: {detailItem.score_breakdown.waiting_time_score} · Stock
                Coverage: {detailItem.score_breakdown.stock_coverage_score}
              </p>
              <p className={styles.notesText} style={{ marginTop: "6px" }}>
                {detailItem.explanation}
              </p>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        isOpen={Boolean(confirmTarget)}
        onClose={closeConfirmModal}
        title="Confirm Stock Allocation"
        description="Explicitly reserves inventory stock atomically in MongoDB."
        footer={
          <>
            <button
              type="button"
              onClick={closeConfirmModal}
              disabled={isCommitting}
              className={workspace.secondaryButton}
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleConfirmAllocation}
              disabled={isCommitting}
              className={workspace.primaryButton}
            >
              {isCommitting ? "Reserving..." : "Confirm & Reserve Stock"}
            </button>
          </>
        }
      >
        {commitError ? (
          <div className={workspace.formErrorBanner} role="alert">
            {commitError}
          </div>
        ) : null}

        {confirmTarget ? (
          <div className={styles.detailStack}>
            <dl className={styles.detailGrid}>
              <div className={styles.detailItem}>
                <dt>Relief Request</dt>
                <dd>
                  <span className={workspace.monoId}>
                    {shortId(confirmTarget.request_id)}
                  </span>{" "}
                  · {confirmTarget.requester_name}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Request Location &amp; Priority</dt>
                <dd>
                  {confirmTarget.request_location} ({confirmTarget.priority})
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Inventory Item</dt>
                <dd>
                  {confirmTarget.matching_inventory_name} (
                  {confirmTarget.matching_inventory_location})
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Quantity to Reserve</dt>
                <dd className={workspace.numeric} style={{ fontWeight: 600 }}>
                  {confirmTarget.recommended_quantity.toLocaleString()}{" "}
                  {confirmTarget.unit}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Current Unreserved Stock</dt>
                <dd className={workspace.numeric}>
                  {(confirmTarget.available_unreserved_quantity ?? 0).toLocaleString()}{" "}
                  {confirmTarget.unit}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Remaining After Reservation</dt>
                <dd className={workspace.numeric} style={{ fontWeight: 600 }}>
                  {remainingAfterCommit.toLocaleString()} {confirmTarget.unit}
                </dd>
              </div>
            </dl>

            <div className={styles.notesBox}>
              <div className={styles.notesLabel}>Reservation Guarantee</div>
              <p className={styles.notesText}>
                This confirmation sends an idempotency key and performs an
                atomic MongoDB reservation so concurrent requests cannot
                over-reserve stock.
              </p>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        isOpen={Boolean(releaseTarget)}
        onClose={closeReleaseModal}
        title="Release Reserved Allocation"
        description="Returns the exact reserved quantity back to unreserved stock while keeping the audit record."
        footer={
          <>
            <button
              type="button"
              onClick={closeReleaseModal}
              disabled={isReleasing}
              className={workspace.secondaryButton}
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleConfirmRelease}
              disabled={isReleasing}
              className={workspace.dangerButton}
            >
              {isReleasing ? "Releasing..." : "Confirm Release"}
            </button>
          </>
        }
      >
        {releaseError ? (
          <div className={workspace.formErrorBanner} role="alert">
            {releaseError}
          </div>
        ) : null}

        {releaseTarget ? (
          <p className={styles.notesText}>
            Release{" "}
            <strong>
              {releaseTarget.allocated_quantity.toLocaleString()} units
            </strong>{" "}
            reserved under allocation{" "}
            <strong className={workspace.monoId}>
              {shortId(releaseTarget.id)}
            </strong>{" "}
            for request{" "}
            <strong className={workspace.monoId}>
              {shortId(releaseTarget.request_id)}
            </strong>
            ? The allocation status will change to <strong>Released</strong> and
            the historical record will be preserved.
          </p>
        ) : null}
      </Modal>
    </div>
  );
}
