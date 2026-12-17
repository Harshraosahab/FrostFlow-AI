import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DataTable } from "../components/DataTable";
import { ErrorState } from "../components/ErrorState";
import { FilterDropdown } from "../components/FilterDropdown";
import { FormField } from "../components/FormField";
import { PlusIcon } from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { Modal } from "../components/Modal";
import { SearchBar } from "../components/SearchBar";
import { StatusBadge } from "../components/StatusBadge";
import {
  CATEGORY_OPTIONS,
  formatCategory,
  formatDateTime,
} from "../data/constants";
import {
  createInventoryItem,
  deleteInventoryItem,
  fetchInventory,
  updateInventoryItem,
} from "../services/inventoryService";
import workspace from "../styles/Workspace.module.css";

const PAGE_SIZE = 10;

const INITIAL_FORM = {
  item_name: "",
  category: "blankets",
  available_quantity: "",
  reserved_quantity: "0",
  unit: "units",
  location: "",
};

function validateInventoryForm(form) {
  const errors = {};
  if (!form.item_name.trim() || form.item_name.trim().length < 2) {
    errors.item_name = "Supply name must be at least 2 characters.";
  }
  const available = Number(form.available_quantity);
  if (
    form.available_quantity === "" ||
    !Number.isInteger(available) ||
    available < 0
  ) {
    errors.available_quantity = "Enter a non-negative whole number.";
  }
  const reserved = Number(form.reserved_quantity === "" ? 0 : form.reserved_quantity);
  if (!Number.isInteger(reserved) || reserved < 0) {
    errors.reserved_quantity = "Enter a non-negative whole number.";
  } else if (Number.isInteger(available) && reserved > available) {
    errors.reserved_quantity = "Reserved quantity cannot exceed physical available quantity.";
  }
  if (!form.unit.trim()) {
    errors.unit = "Unit is required (e.g., units, kits, sets).";
  }
  if (!form.location.trim() || form.location.trim().length < 2) {
    errors.location = "Location or depot name is required.";
  }
  return errors;
}

export function InventoryPage() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [inventory, setInventory] = useState([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const [searchQuery, setSearchQuery] = useState(searchParams.get("q") || "");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [locationFilter, setLocationFilter] = useState("");
  const [currentPage, setCurrentPage] = useState(1);

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingItem, setEditingItem] = useState(null);
  const [formState, setFormState] = useState(INITIAL_FORM);
  const [formErrors, setFormErrors] = useState({});
  const [submitError, setSubmitError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [deletingItem, setDeletingItem] = useState(null);
  const [deleteError, setDeleteError] = useState("");
  const [isDeleting, setIsDeleting] = useState(false);

  const [successMessage, setSuccessMessage] = useState("");

  useEffect(() => {
    const paramQuery = searchParams.get("q");
    if (paramQuery !== null && paramQuery !== searchQuery) {
      setSearchQuery(paramQuery);
      setCurrentPage(1);
    }
  }, [searchParams]);

  const loadInventory = useCallback(
    async (signal) => {
      setIsLoading(true);
      setLoadError(null);
      try {
        const payload = await fetchInventory(
          {
            search: searchQuery.trim() || undefined,
            category: categoryFilter,
            location: locationFilter.trim() || undefined,
            limit: PAGE_SIZE,
            offset: (currentPage - 1) * PAGE_SIZE,
          },
          { signal }
        );
        setInventory(payload.items || []);
        setTotal(payload.total ?? 0);
      } catch (error) {
        if (error.code === "request_aborted") {
          return;
        }
        setLoadError(error.message || "Unable to load inventory records.");
      } finally {
        setIsLoading(false);
      }
    },
    [searchQuery, categoryFilter, locationFilter, currentPage]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadInventory(controller.signal);
    return () => controller.abort();
  }, [loadInventory]);

  const metrics = useMemo(() => {
    const physicalUnits = inventory.reduce(
      (sum, item) => sum + item.available_quantity,
      0
    );
    const reservedUnits = inventory.reduce(
      (sum, item) => sum + item.reserved_quantity,
      0
    );
    const unreservedUnits = inventory.reduce(
      (sum, item) => sum + (item.unreserved_quantity ?? 0),
      0
    );
    const alertCount = inventory.filter(
      (item) =>
        item.stock_status === "low_stock" || item.stock_status === "out_of_stock"
    ).length;
    return {
      totalSkus: total,
      physicalUnits,
      reservedUnits,
      unreservedUnits,
      alertCount,
    };
  }, [inventory, total]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    categoryFilter !== "ALL" ||
    Boolean(locationFilter.trim());

  const resetFilters = () => {
    setSearchQuery("");
    setCategoryFilter("ALL");
    setLocationFilter("");
    setCurrentPage(1);
    if (searchParams.has("q")) {
      setSearchParams({});
    }
  };

  const openCreateModal = () => {
    setEditingItem(null);
    setFormState(INITIAL_FORM);
    setFormErrors({});
    setSubmitError("");
    setIsModalOpen(true);
  };

  const openEditModal = (row) => {
    setEditingItem(row);
    setFormState({
      item_name: row.item_name,
      category: row.category,
      available_quantity: String(row.available_quantity),
      reserved_quantity: String(row.reserved_quantity),
      unit: row.unit,
      location: row.location,
    });
    setFormErrors({});
    setSubmitError("");
    setIsModalOpen(true);
  };

  const closeModal = () => {
    if (isSubmitting) {
      return;
    }
    setIsModalOpen(false);
    setEditingItem(null);
    setFormErrors({});
    setSubmitError("");
  };

  const updateField = (field, value) => {
    setFormState((prev) => ({ ...prev, [field]: value }));
    if (formErrors[field]) {
      setFormErrors((prev) => {
        const next = { ...prev };
        delete next[field];
        return next;
      });
    }
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    const errors = validateInventoryForm(formState);
    if (Object.keys(errors).length > 0) {
      setFormErrors(errors);
      return;
    }

    setIsSubmitting(true);
    setSubmitError("");

    const payload = {
      item_name: formState.item_name.trim(),
      category: formState.category,
      available_quantity: Number(formState.available_quantity),
      reserved_quantity: Number(formState.reserved_quantity || 0),
      unit: formState.unit.trim(),
      location: formState.location.trim(),
    };

    try {
      if (editingItem) {
        const updated = await updateInventoryItem(editingItem.id, payload);
        setSuccessMessage(
          `Updated "${updated.item_name}" (${updated.unreserved_quantity} ${updated.unit} unreserved) in MongoDB.`
        );
      } else {
        const created = await createInventoryItem(payload);
        setSuccessMessage(
          `Added "${created.item_name}" at ${created.location} to MongoDB inventory.`
        );
        setCurrentPage(1);
      }
      setIsModalOpen(false);
      setEditingItem(null);
      await loadInventory();
    } catch (error) {
      setSubmitError(error.message || "Failed to save inventory item.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deletingItem) {
      return;
    }
    setIsDeleting(true);
    setDeleteError("");
    try {
      await deleteInventoryItem(deletingItem.id);
      setSuccessMessage(
        `Deleted "${deletingItem.item_name}" from MongoDB inventory.`
      );
      setDeletingItem(null);
      if (inventory.length === 1 && currentPage > 1) {
        setCurrentPage((p) => p - 1);
      } else {
        await loadInventory();
      }
    } catch (error) {
      setDeleteError(error.message || "Failed to delete inventory item.");
    } finally {
      setIsDeleting(false);
    }
  };

  const columns = [
    {
      key: "item_name",
      header: "Supply Name",
      render: (row) => (
        <div>
          <div style={{ fontWeight: 600 }}>{row.item_name}</div>
          <div style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>
            {row.location}
          </div>
        </div>
      ),
    },
    {
      key: "category",
      header: "Category",
      render: (row) => formatCategory(row.category),
    },
    {
      key: "available_quantity",
      header: "Physical Stock",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.available_quantity.toLocaleString()}
        </span>
      ),
    },
    {
      key: "reserved_quantity",
      header: "Reserved",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.reserved_quantity.toLocaleString()}
        </span>
      ),
    },
    {
      key: "unreserved_quantity",
      header: "Unreserved",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric} style={{ fontWeight: 600 }}>
          {(row.unreserved_quantity ?? 0).toLocaleString()}
        </span>
      ),
    },
    { key: "unit", header: "Unit" },
    {
      key: "updated_at",
      header: "Last Updated",
      render: (row) => formatDateTime(row.updated_at),
    },
    {
      key: "stock_status",
      header: "Stock Status",
      render: (row) => <StatusBadge status={row.stock_status} />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (row) => (
        <div className={workspace.rowActions}>
          <button
            type="button"
            onClick={() => openEditModal(row)}
            className={workspace.tableActionButton}
          >
            Edit
          </button>
          <button
            type="button"
            onClick={() => {
              setDeleteError("");
              setDeletingItem(row);
            }}
            className={workspace.tableDangerButton}
          >
            Delete
          </button>
        </div>
      ),
    },
  ];

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h2 className={workspace.heading}>Inventory</h2>
          <p className={workspace.subheading}>
            Manage physical relief stock, reserved allocations, and unreserved
            availability in MongoDB.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreateModal}
          className={workspace.primaryButton}
        >
          <PlusIcon size={15} />
          <span>Add Inventory</span>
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

      <section className={workspace.metricsGrid} aria-label="Inventory overview">
        <MetricCard
          label="Tracked Supply Lines"
          value={metrics.totalSkus}
          caption="Total items in MongoDB"
          tag="Live DB"
        />
        <MetricCard
          label="Unreserved Stock"
          value={metrics.unreservedUnits.toLocaleString()}
          caption="Physical minus reserved units"
          tag="Live DB"
        />
        <MetricCard
          label="Reserved Stock"
          value={metrics.reservedUnits.toLocaleString()}
          caption="Earmarked units on visible page"
          tag="Live DB"
        />
        <MetricCard
          label="Low / Out of Stock"
          value={metrics.alertCount}
          caption="Items needing replenishment"
          tag="Live DB"
        />
      </section>

      <section className={workspace.filterPanel} aria-label="Inventory filters">
        <SearchBar
          id="inventory-search"
          label="Search item name"
          value={searchQuery}
          onChange={(val) => {
            setSearchQuery(val);
            setCurrentPage(1);
          }}
          placeholder="Search Thermal Blankets, Medical Kits..."
        />

        <SearchBar
          id="inventory-location-filter"
          label="Filter by location"
          value={locationFilter}
          onChange={(val) => {
            setLocationFilter(val);
            setCurrentPage(1);
          }}
          placeholder="e.g., Chandigarh, Jammu..."
        />

        <FilterDropdown
          id="inventory-category"
          label="Category"
          value={categoryFilter}
          onChange={(val) => {
            setCategoryFilter(val);
            setCurrentPage(1);
          }}
          options={CATEGORY_OPTIONS}
          allLabel="All categories"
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

      {isLoading ? (
        <LoadingState message="Loading inventory from MongoDB..." />
      ) : loadError ? (
        <ErrorState
          title="Unable to Load Inventory"
          message={loadError}
          actionLabel="Retry"
          onRetry={() => loadInventory()}
        />
      ) : (
        <>
          <DataTable
            columns={columns}
            rows={inventory}
            emptyTitle={
              hasActiveFilters
                ? "No inventory items match your filters"
                : "No inventory records in database"
            }
            emptyDescription={
              hasActiveFilters
                ? "Adjust the search query, location, or category filter."
                : "Click Add Inventory to register your first supply depot item."
            }
            emptyActionLabel={
              hasActiveFilters ? "Reset filters" : "Add Inventory"
            }
            onEmptyAction={hasActiveFilters ? resetFilters : openCreateModal}
          />

          {total > 0 ? (
            <div className={workspace.pagination}>
              <span>
                Showing {(currentPage - 1) * PAGE_SIZE + 1}–
                {Math.min(currentPage * PAGE_SIZE, total)} of {total} items
              </span>
              <div className={workspace.paginationButtons}>
                <button
                  type="button"
                  onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                  disabled={currentPage <= 1}
                  className={workspace.secondaryButton}
                >
                  Previous
                </button>
                <span>
                  Page {currentPage} of {totalPages}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    setCurrentPage((p) => Math.min(totalPages, p + 1))
                  }
                  disabled={currentPage >= totalPages}
                  className={workspace.secondaryButton}
                >
                  Next
                </button>
              </div>
            </div>
          ) : null}
        </>
      )}

      <Modal
        isOpen={isModalOpen}
        onClose={closeModal}
        title={editingItem ? "Edit Inventory Item" : "Add Inventory Item"}
        description="Physical stock (available_quantity) must always be greater than or equal to reserved_quantity."
        footer={
          <>
            <button
              type="button"
              onClick={closeModal}
              disabled={isSubmitting}
              className={workspace.secondaryButton}
            >
              Cancel
            </button>
            <button
              type="submit"
              form="inventory-form"
              disabled={isSubmitting}
              className={workspace.primaryButton}
            >
              {isSubmitting
                ? "Saving..."
                : editingItem
                ? "Save Changes"
                : "Add Inventory Item"}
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
          id="inventory-form"
          onSubmit={handleSubmit}
          className={workspace.formGrid}
          noValidate
        >
          <FormField
            id="inv-name"
            label="Supply name"
            required
            error={formErrors.item_name}
          >
            <input
              id="inv-name"
              type="text"
              value={formState.item_name}
              onChange={(e) => updateField("item_name", e.target.value)}
              placeholder="e.g., Thermal Wool Blankets"
              aria-invalid={Boolean(formErrors.item_name)}
            />
          </FormField>

          <div className={workspace.formRow}>
            <FormField
              id="inv-category"
              label="Category"
              required
              error={formErrors.category}
            >
              <select
                id="inv-category"
                value={formState.category}
                onChange={(e) => updateField("category", e.target.value)}
              >
                {CATEGORY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </FormField>

            <FormField
              id="inv-unit"
              label="Unit"
              required
              error={formErrors.unit}
            >
              <input
                id="inv-unit"
                type="text"
                value={formState.unit}
                onChange={(e) => updateField("unit", e.target.value)}
                placeholder="e.g., units, kits, sets"
                aria-invalid={Boolean(formErrors.unit)}
              />
            </FormField>
          </div>

          <div className={workspace.formRow}>
            <FormField
              id="inv-available"
              label="Physical available quantity"
              required
              error={formErrors.available_quantity}
            >
              <input
                id="inv-available"
                type="number"
                min="0"
                step="1"
                value={formState.available_quantity}
                onChange={(e) => updateField("available_quantity", e.target.value)}
                placeholder="e.g., 500"
                aria-invalid={Boolean(formErrors.available_quantity)}
              />
            </FormField>

            <FormField
              id="inv-reserved"
              label="Reserved quantity"
              error={formErrors.reserved_quantity}
            >
              <input
                id="inv-reserved"
                type="number"
                min="0"
                step="1"
                value={formState.reserved_quantity}
                onChange={(e) => updateField("reserved_quantity", e.target.value)}
                aria-invalid={Boolean(formErrors.reserved_quantity)}
              />
            </FormField>
          </div>

          <FormField
            id="inv-location"
            label="Warehouse / location"
            required
            error={formErrors.location}
          >
            <input
              id="inv-location"
              type="text"
              value={formState.location}
              onChange={(e) => updateField("location", e.target.value)}
              placeholder="e.g., Central Hub - Chandigarh"
              aria-invalid={Boolean(formErrors.location)}
            />
          </FormField>
        </form>
      </Modal>

      <Modal
        isOpen={Boolean(deletingItem)}
        onClose={() => !isDeleting && setDeletingItem(null)}
        title="Delete Inventory Item"
        description="This permanently removes the inventory item from MongoDB."
        footer={
          <>
            <button
              type="button"
              onClick={() => setDeletingItem(null)}
              disabled={isDeleting}
              className={workspace.secondaryButton}
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleConfirmDelete}
              disabled={isDeleting}
              className={workspace.dangerButton}
            >
              {isDeleting ? "Deleting..." : "Delete Item"}
            </button>
          </>
        }
      >
        {deleteError ? (
          <div className={workspace.formErrorBanner} role="alert">
            {deleteError}
          </div>
        ) : null}
        {deletingItem ? (
          <p style={{ fontSize: "13.5px", color: "var(--color-text-secondary)" }}>
            Are you sure you want to delete{" "}
            <strong>{deletingItem.item_name}</strong> ({deletingItem.location})?
          </p>
        ) : null}
      </Modal>
    </div>
  );
}
