import { useMemo, useState } from "react";
import { DataTable } from "../components/DataTable";
import { DemoNotice } from "../components/DemoNotice";
import { FilterDropdown } from "../components/FilterDropdown";
import { MetricCard } from "../components/MetricCard";
import { Modal } from "../components/Modal";
import { PriorityBadge } from "../components/PriorityBadge";
import { SearchBar } from "../components/SearchBar";
import { StatusBadge } from "../components/StatusBadge";
import { useDemoOperations } from "../context/DemoOperationsContext";
import { PRIORITY_LEVELS } from "../data/demoData";
import workspace from "../styles/Workspace.module.css";
import styles from "./ResourceAllocationPage.module.css";

const ALLOCATION_STATUSES = [
  "Awaiting Engine",
  "Needs Stock Review",
  "Pending Review",
  "Draft Plan",
];

export function ResourceAllocationPage() {
  const { allocations } = useDemoOperations();

  const [searchQuery, setSearchQuery] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [selectedAllocation, setSelectedAllocation] = useState(null);

  const metrics = useMemo(() => {
    const pendingCount = allocations.length;
    const totalRequestedUnits = allocations.reduce(
      (sum, item) => sum + item.requestedQuantity,
      0
    );
    const urgentCount = allocations.filter(
      (item) => item.priority === "Critical" || item.priority === "High"
    ).length;
    const uniqueDepots = new Set(allocations.map((a) => a.candidateDepot)).size;

    return {
      pendingCount,
      totalRequestedUnits,
      urgentCount,
      uniqueDepots,
    };
  }, [allocations]);

  const filteredAllocations = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return allocations.filter((item) => {
      const matchesQuery =
        !query ||
        item.id.toLowerCase().includes(query) ||
        item.requestId.toLowerCase().includes(query) ||
        item.location.toLowerCase().includes(query) ||
        item.requestedSupply.toLowerCase().includes(query);

      const matchesPriority =
        priorityFilter === "ALL" || item.priority === priorityFilter;
      const matchesStatus =
        statusFilter === "ALL" || item.allocationStatus === statusFilter;

      return matchesQuery && matchesPriority && matchesStatus;
    });
  }, [allocations, searchQuery, priorityFilter, statusFilter]);

  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    priorityFilter !== "ALL" ||
    statusFilter !== "ALL";

  const resetFilters = () => {
    setSearchQuery("");
    setPriorityFilter("ALL");
    setStatusFilter("ALL");
  };

  const columns = [
    {
      key: "id",
      header: "Queue ID",
      render: (row) => <span className={workspace.monoId}>{row.id}</span>,
    },
    {
      key: "requestId",
      header: "Request ID",
      render: (row) => (
        <span className={workspace.monoId}>{row.requestId}</span>
      ),
    },
    {
      key: "priority",
      header: "Priority",
      render: (row) => <PriorityBadge priority={row.priority} />,
    },
    { key: "location", header: "Location" },
    { key: "requestedSupply", header: "Requested Supply" },
    {
      key: "requestedQuantity",
      header: "Requested Qty",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.requestedQuantity.toLocaleString()} {row.unit}
        </span>
      ),
    },
    {
      key: "allocationStatus",
      header: "Allocation Status",
      render: (row) => <StatusBadge status={row.allocationStatus} />,
    },
    {
      key: "actions",
      header: "Details",
      align: "right",
      render: (row) => (
        <button
          type="button"
          onClick={() => setSelectedAllocation(row)}
          className={styles.inspectButton}
        >
          View details
        </button>
      ),
    },
  ];

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h2 className={workspace.heading}>Resource Allocation</h2>
          <p className={workspace.subheading}>
            Preview pending winter relief allocation candidates awaiting
            automated optimization.
          </p>
        </div>
      </div>

      <DemoNotice
        title="Demonstration Interface — Awaiting Backend Integration"
        message="This workspace previews the allocation queue structure only. Automated allocation optimization and dispatch execution are not active in Part 2; no supplies have been allocated."
      />

      <section className={workspace.metricsGrid} aria-label="Allocation overview">
        <MetricCard
          label="Pending Queue Items"
          value={metrics.pendingCount}
          caption="Sample requests awaiting allocation"
        />
        <MetricCard
          label="Total Requested Units"
          value={metrics.totalRequestedUnits.toLocaleString()}
          caption="Combined sample supply demand"
        />
        <MetricCard
          label="Critical & High Priority"
          value={metrics.urgentCount}
          caption="Prioritized in queue preview"
        />
        <MetricCard
          label="Candidate Depots"
          value={metrics.uniqueDepots}
          caption="Sample hubs mapped for review"
        />
      </section>

      <section className={workspace.filterPanel} aria-label="Allocation filters">
        <SearchBar
          id="allocation-search"
          label="Search queue, location, or supply"
          value={searchQuery}
          onChange={setSearchQuery}
          placeholder="Search ALLOC-301, Leh District, or Blankets..."
        />

        <FilterDropdown
          id="allocation-priority"
          label="Priority"
          value={priorityFilter}
          onChange={setPriorityFilter}
          options={PRIORITY_LEVELS}
          allLabel="All priorities"
        />

        <FilterDropdown
          id="allocation-status"
          label="Allocation Status"
          value={statusFilter}
          onChange={setStatusFilter}
          options={ALLOCATION_STATUSES}
          allLabel="All statuses"
        />

        {hasActiveFilters ? (
          <button
            type="button"
            onClick={resetFilters}
            className={workspace.secondaryButton}
          >
            Reset filters
          </button>
        ) : null}
      </section>

      <DataTable
        columns={columns}
        rows={filteredAllocations}
        emptyTitle="No pending allocation items match your filters"
        emptyDescription="Reset the search or status filters to view the sample allocation queue."
        emptyActionLabel={hasActiveFilters ? "Reset filters" : undefined}
        onEmptyAction={hasActiveFilters ? resetFilters : undefined}
      />

      <Modal
        isOpen={Boolean(selectedAllocation)}
        onClose={() => setSelectedAllocation(null)}
        title={
          selectedAllocation
            ? `Allocation Preview · ${selectedAllocation.id}`
            : "Allocation Preview"
        }
        description="Read-only demonstration details. Execution requires backend allocation services (planned for later phases)."
        footer={
          <button
            type="button"
            onClick={() => setSelectedAllocation(null)}
            className={workspace.secondaryButton}
          >
            Close
          </button>
        }
      >
        {selectedAllocation ? (
          <div className={styles.detailStack}>
            <div className={styles.detailBanner}>
              <PriorityBadge priority={selectedAllocation.priority} />
              <StatusBadge status={selectedAllocation.allocationStatus} />
            </div>

            <dl className={styles.detailGrid}>
              <div className={styles.detailItem}>
                <dt>Linked Request ID</dt>
                <dd className={workspace.monoId}>
                  {selectedAllocation.requestId}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Target Location</dt>
                <dd>{selectedAllocation.location}</dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Requested Supply</dt>
                <dd>{selectedAllocation.requestedSupply}</dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Requested Quantity</dt>
                <dd className={workspace.numeric}>
                  {selectedAllocation.requestedQuantity.toLocaleString()}{" "}
                  {selectedAllocation.unit}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Candidate Source Depot (Sample)</dt>
                <dd>{selectedAllocation.candidateDepot}</dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Optimization Status</dt>
                <dd>{selectedAllocation.estimatedTransit}</dd>
              </div>
            </dl>

            <div className={styles.notesBox}>
              <div className={styles.notesLabel}>Coordinator Notes</div>
              <p className={styles.notesText}>{selectedAllocation.notes}</p>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
