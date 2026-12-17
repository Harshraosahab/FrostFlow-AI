import { useCallback, useEffect, useMemo, useState } from "react";
import { DataTable } from "../components/DataTable";
import { DemoNotice } from "../components/DemoNotice";
import { ErrorState } from "../components/ErrorState";
import { FilterDropdown } from "../components/FilterDropdown";
import { FormField } from "../components/FormField";
import { PlusIcon } from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { Modal } from "../components/Modal";
import { PriorityBadge } from "../components/PriorityBadge";
import { StatusBadge } from "../components/StatusBadge";
import {
  ALLOCATION_STATUS_OPTIONS,
  formatCategory,
  formatDateTime,
  shortId,
} from "../data/constants";
import {
  createAllocation,
  fetchAllocations,
} from "../services/allocationsService";
import { fetchInventory } from "../services/inventoryService";
import { fetchRequests } from "../services/requestsService";
import workspace from "../styles/Workspace.module.css";
import styles from "./ResourceAllocationPage.module.css";

const INITIAL_FORM = {
  request_id: "",
  inventory_id: "",
  allocated_quantity: "",
  status: "pending",
};

export function ResourceAllocationPage() {
  const [allocations, setAllocations] = useState([]);
  const [requests, setRequests] = useState([]);
  const [inventory, setInventory] = useState([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const [statusFilter, setStatusFilter] = useState("ALL");
  const [selectedAllocation, setSelectedAllocation] = useState(null);

  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [formState, setFormState] = useState(INITIAL_FORM);
  const [formErrors, setFormErrors] = useState({});
  const [submitError, setSubmitError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [successMessage, setSuccessMessage] = useState("");

  const loadData = useCallback(
    async (signal) => {
      setIsLoading(true);
      setLoadError(null);
      try {
        const [allocPayload, reqPayload, invPayload] = await Promise.all([
          fetchAllocations(
            {
              status: statusFilter,
              limit: 50,
              offset: 0,
            },
            { signal }
          ),
          fetchRequests({ limit: 100, offset: 0 }, { signal }),
          fetchInventory({ limit: 100, offset: 0 }, { signal }),
        ]);

        setAllocations(allocPayload.items || []);
        setTotal(allocPayload.total ?? 0);
        setRequests(reqPayload.items || []);
        setInventory(invPayload.items || []);
      } catch (error) {
        if (error.code === "request_aborted") {
          return;
        }
        setLoadError(error.message || "Unable to load allocation records.");
      } finally {
        setIsLoading(false);
      }
    },
    [statusFilter]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadData(controller.signal);
    return () => controller.abort();
  }, [loadData]);

  const requestMap = useMemo(
    () => Object.fromEntries(requests.map((r) => [r.id, r])),
    [requests]
  );

  const inventoryMap = useMemo(
    () => Object.fromEntries(inventory.map((i) => [i.id, i])),
    [inventory]
  );

  const enrichedAllocations = useMemo(
    () =>
      allocations.map((alloc) => ({
        ...alloc,
        request: requestMap[alloc.request_id] || null,
        inventoryItem: inventoryMap[alloc.inventory_id] || null,
      })),
    [allocations, requestMap, inventoryMap]
  );

  const metrics = useMemo(() => {
    const pendingRecords = allocations.filter(
      (item) => item.status === "pending"
    ).length;
    const totalRecordedQty = allocations.reduce(
      (sum, item) => sum + item.allocated_quantity,
      0
    );
    const pendingRequestsCount = requests.filter(
      (req) => req.status === "pending"
    ).length;

    return {
      storedCount: total,
      pendingRecords,
      totalRecordedQty,
      pendingRequestsCount,
    };
  }, [allocations, total, requests]);

  const openCreateModal = () => {
    setFormState({
      request_id: requests[0]?.id || "",
      inventory_id: inventory[0]?.id || "",
      allocated_quantity: "",
      status: "pending",
    });
    setFormErrors({});
    setSubmitError("");
    setIsCreateOpen(true);
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    const errors = {};
    if (!formState.request_id.trim()) {
      errors.request_id = "Select or enter an existing relief request ID.";
    }
    if (!formState.inventory_id.trim()) {
      errors.inventory_id = "Select or enter an existing inventory ID.";
    }
    const qty = Number(formState.allocated_quantity);
    if (!formState.allocated_quantity || !Number.isInteger(qty) || qty <= 0) {
      errors.allocated_quantity = "Enter a positive whole number quantity.";
    }
    if (Object.keys(errors).length > 0) {
      setFormErrors(errors);
      return;
    }

    setIsSubmitting(true);
    setSubmitError("");
    try {
      const created = await createAllocation({
        request_id: formState.request_id.trim(),
        inventory_id: formState.inventory_id.trim(),
        allocated_quantity: qty,
        status: formState.status,
      });
      setSuccessMessage(
        `Allocation record ${shortId(created.id)} stored in MongoDB. Note: inventory stock is not automatically deducted in Part 3.`
      );
      setIsCreateOpen(false);
      await loadData();
    } catch (error) {
      setSubmitError(error.message || "Failed to store allocation record.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const columns = [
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
      header: "Request",
      render: (row) => (
        <div>
          <span className={workspace.monoId} title={row.request_id}>
            {shortId(row.request_id)}
          </span>
          {row.request ? (
            <div style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>
              {row.request.location}
            </div>
          ) : null}
        </div>
      ),
    },
    {
      key: "priority",
      header: "Request Priority",
      render: (row) =>
        row.request ? (
          <PriorityBadge priority={row.request.priority} />
        ) : (
          <span>—</span>
        ),
    },
    {
      key: "inventory_id",
      header: "Inventory Supply",
      render: (row) =>
        row.inventoryItem ? (
          <div>
            <div style={{ fontWeight: 500 }}>{row.inventoryItem.item_name}</div>
            <div style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>
              {row.inventoryItem.location}
            </div>
          </div>
        ) : (
          <span className={workspace.monoId}>{shortId(row.inventory_id)}</span>
        ),
    },
    {
      key: "allocated_quantity",
      header: "Recorded Qty",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.allocated_quantity.toLocaleString()}{" "}
          {row.inventoryItem?.unit || "units"}
        </span>
      ),
    },
    {
      key: "status",
      header: "Record Status",
      render: (row) => <StatusBadge status={row.status} />,
    },
    {
      key: "created_at",
      header: "Recorded At",
      render: (row) => formatDateTime(row.created_at),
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
            Store and inspect allocation link records between relief requests
            and inventory items.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreateModal}
          className={workspace.primaryButton}
        >
          <PlusIcon size={15} />
          <span>Record Allocation Entry</span>
        </button>
      </div>

      <DemoNotice
        title="Awaiting Intelligent Allocation Integration (Part 6)"
        message="Records stored here link existing requests and inventory in MongoDB for tracking only. Automated allocation optimization is not implemented yet, and storing a record does not deduct inventory stock."
      />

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
          label="Stored Allocation Records"
          value={metrics.storedCount}
          caption="Saved in MongoDB allocations"
          tag="Live DB"
        />
        <MetricCard
          label="Pending Records"
          value={metrics.pendingRecords}
          caption="Awaiting future dispatch engine"
          tag="Live DB"
        />
        <MetricCard
          label="Recorded Quantities"
          value={metrics.totalRecordedQty.toLocaleString()}
          caption="Units referenced (not deducted)"
          tag="Live DB"
        />
        <MetricCard
          label="Pending Requests"
          value={metrics.pendingRequestsCount}
          caption="Open requests eligible in Part 6"
          tag="Live DB"
        />
      </section>

      <section className={workspace.filterPanel} aria-label="Allocation filters">
        <FilterDropdown
          id="allocation-status"
          label="Record status"
          value={statusFilter}
          onChange={setStatusFilter}
          options={ALLOCATION_STATUS_OPTIONS}
          allLabel="All statuses"
        />

        {statusFilter !== "ALL" ? (
          <button
            type="button"
            onClick={() => setStatusFilter("ALL")}
            className={workspace.secondaryButton}
          >
            Reset filter
          </button>
        ) : null}
      </section>

      {isLoading ? (
        <LoadingState message="Loading allocation records from MongoDB..." />
      ) : loadError ? (
        <ErrorState
          title="Unable to Load Allocations"
          message={loadError}
          actionLabel="Retry"
          onRetry={() => loadData()}
        />
      ) : (
        <DataTable
          columns={columns}
          rows={enrichedAllocations}
          emptyTitle="No allocation records stored yet"
          emptyDescription="Store a basic allocation record linking an existing relief request and inventory item, or wait for automated allocation in Part 6."
          emptyActionLabel="Record Allocation Entry"
          onEmptyAction={openCreateModal}
        />
      )}

      <Modal
        isOpen={Boolean(selectedAllocation)}
        onClose={() => setSelectedAllocation(null)}
        title={
          selectedAllocation
            ? `Allocation Record · ${shortId(selectedAllocation.id)}`
            : "Allocation Record"
        }
        description="Stored allocation record details. No automatic stock deduction occurs in Part 3."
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
              {selectedAllocation.request ? (
                <PriorityBadge priority={selectedAllocation.request.priority} />
              ) : null}
              <StatusBadge status={selectedAllocation.status} />
            </div>

            <dl className={styles.detailGrid}>
              <div className={styles.detailItem}>
                <dt>Allocation ID</dt>
                <dd className={workspace.monoId}>{selectedAllocation.id}</dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Request ID</dt>
                <dd className={workspace.monoId}>
                  {selectedAllocation.request_id}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Inventory ID</dt>
                <dd className={workspace.monoId}>
                  {selectedAllocation.inventory_id}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Recorded Quantity</dt>
                <dd className={workspace.numeric}>
                  {selectedAllocation.allocated_quantity.toLocaleString()}{" "}
                  {selectedAllocation.inventoryItem?.unit || "units"}
                </dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Target Location</dt>
                <dd>{selectedAllocation.request?.location || "Unavailable"}</dd>
              </div>
              <div className={styles.detailItem}>
                <dt>Supply Category</dt>
                <dd>
                  {selectedAllocation.inventoryItem
                    ? formatCategory(selectedAllocation.inventoryItem.category)
                    : "Unavailable"}
                </dd>
              </div>
            </dl>

            <div className={styles.notesBox}>
              <div className={styles.notesLabel}>Part 3 Scope Notice</div>
              <p className={styles.notesText}>
                This record confirms the referenced request and inventory item
                exist in MongoDB. Transactional stock reservation and automated
                matching will be enabled in Part 6.
              </p>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        isOpen={isCreateOpen}
        onClose={() => !isSubmitting && setIsCreateOpen(false)}
        title="Record Allocation Entry"
        description="Links an existing request and inventory item in MongoDB without deducting stock."
        footer={
          <>
            <button
              type="button"
              onClick={() => setIsCreateOpen(false)}
              disabled={isSubmitting}
              className={workspace.secondaryButton}
            >
              Cancel
            </button>
            <button
              type="submit"
              form="create-allocation-form"
              disabled={isSubmitting}
              className={workspace.primaryButton}
            >
              {isSubmitting ? "Saving..." : "Store Allocation Record"}
            </button>
          </>
        }
      >
        {submitError ? (
          <div className={workspace.formErrorBanner} role="alert">
            {submitError}
          </div>
        ) : null}

        <form
          id="create-allocation-form"
          onSubmit={handleSubmit}
          className={workspace.formGrid}
          noValidate
        >
          <FormField
            id="alloc-request"
            label="Relief request"
            required
            error={formErrors.request_id}
          >
            {requests.length > 0 ? (
              <select
                id="alloc-request"
                value={formState.request_id}
                onChange={(e) =>
                  setFormState((p) => ({ ...p, request_id: e.target.value }))
                }
              >
                {requests.map((req) => (
                  <option key={req.id} value={req.id}>
                    {shortId(req.id)} · {req.location} ({formatCategory(req.category)} — {req.quantity} {req.unit})
                  </option>
                ))}
              </select>
            ) : (
              <input
                id="alloc-request"
                type="text"
                value={formState.request_id}
                onChange={(e) =>
                  setFormState((p) => ({ ...p, request_id: e.target.value }))
                }
                placeholder="Enter existing request UUID"
              />
            )}
          </FormField>

          <FormField
            id="alloc-inventory"
            label="Inventory item"
            required
            error={formErrors.inventory_id}
          >
            {inventory.length > 0 ? (
              <select
                id="alloc-inventory"
                value={formState.inventory_id}
                onChange={(e) =>
                  setFormState((p) => ({ ...p, inventory_id: e.target.value }))
                }
              >
                {inventory.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.item_name} ({item.location} — {item.unreserved_quantity} {item.unit} unreserved)
                  </option>
                ))}
              </select>
            ) : (
              <input
                id="alloc-inventory"
                type="text"
                value={formState.inventory_id}
                onChange={(e) =>
                  setFormState((p) => ({ ...p, inventory_id: e.target.value }))
                }
                placeholder="Enter existing inventory UUID"
              />
            )}
          </FormField>

          <div className={workspace.formRow}>
            <FormField
              id="alloc-qty"
              label="Allocated quantity"
              required
              error={formErrors.allocated_quantity}
            >
              <input
                id="alloc-qty"
                type="number"
                min="1"
                step="1"
                value={formState.allocated_quantity}
                onChange={(e) =>
                  setFormState((p) => ({
                    ...p,
                    allocated_quantity: e.target.value,
                  }))
                }
                placeholder="e.g., 50"
                aria-invalid={Boolean(formErrors.allocated_quantity)}
              />
            </FormField>

            <FormField id="alloc-status" label="Record status" required>
              <select
                id="alloc-status"
                value={formState.status}
                onChange={(e) =>
                  setFormState((p) => ({ ...p, status: e.target.value }))
                }
              >
                {ALLOCATION_STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </FormField>
          </div>
        </form>
      </Modal>
    </div>
  );
}
