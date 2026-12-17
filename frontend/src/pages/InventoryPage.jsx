import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DataTable } from "../components/DataTable";
import { DemoNotice } from "../components/DemoNotice";
import { FilterDropdown } from "../components/FilterDropdown";
import { FormField } from "../components/FormField";
import { PlusIcon } from "../components/Icons";
import { MetricCard } from "../components/MetricCard";
import { Modal } from "../components/Modal";
import { SearchBar } from "../components/SearchBar";
import { StatusBadge } from "../components/StatusBadge";
import { useDemoOperations } from "../context/DemoOperationsContext";
import { RELIEF_CATEGORIES } from "../data/demoData";
import workspace from "../styles/Workspace.module.css";

const STOCK_STATUS_OPTIONS = ["Healthy", "Low Stock", "Critical"];

const INITIAL_FORM = {
  supplyName: "",
  category: "Blankets",
  availableQuantity: "",
  reservedQuantity: "0",
  unit: "units",
  warehouse: "",
};

function validateInventoryForm(form) {
  const errors = {};
  if (!form.supplyName.trim()) {
    errors.supplyName = "Supply name is required.";
  }
  const available = Number(form.availableQuantity);
  if (
    form.availableQuantity === "" ||
    !Number.isInteger(available) ||
    available < 0
  ) {
    errors.availableQuantity = "Enter a non-negative whole number.";
  }
  const reserved = Number(form.reservedQuantity || 0);
  if (!Number.isInteger(reserved) || reserved < 0) {
    errors.reservedQuantity = "Enter a non-negative whole number.";
  }
  if (!form.unit.trim()) {
    errors.unit = "Unit is required (e.g., units, kits, sets).";
  }
  if (!form.warehouse.trim()) {
    errors.warehouse = "Warehouse or depot name is required.";
  }
  return errors;
}

export function InventoryPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { inventory, addDemoInventoryItem } = useDemoOperations();

  const [searchQuery, setSearchQuery] = useState(searchParams.get("q") || "");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [formState, setFormState] = useState(INITIAL_FORM);
  const [formErrors, setFormErrors] = useState({});
  const [successMessage, setSuccessMessage] = useState("");

  useEffect(() => {
    const paramQuery = searchParams.get("q");
    if (paramQuery !== null && paramQuery !== searchQuery) {
      setSearchQuery(paramQuery);
    }
  }, [searchParams]);

  const metrics = useMemo(() => {
    const totalSkus = inventory.length;
    const totalAvailable = inventory.reduce(
      (sum, item) => sum + item.availableQuantity,
      0
    );
    const totalReserved = inventory.reduce(
      (sum, item) => sum + item.reservedQuantity,
      0
    );
    const alertCount = inventory.filter(
      (item) =>
        item.stockStatus === "Low Stock" || item.stockStatus === "Critical"
    ).length;
    return { totalSkus, totalAvailable, totalReserved, alertCount };
  }, [inventory]);

  const filteredInventory = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return inventory.filter((item) => {
      const matchesQuery =
        !query ||
        item.supplyName.toLowerCase().includes(query) ||
        item.warehouse.toLowerCase().includes(query) ||
        item.id.toLowerCase().includes(query);

      const matchesCategory =
        categoryFilter === "ALL" || item.category === categoryFilter;
      const matchesStatus =
        statusFilter === "ALL" || item.stockStatus === statusFilter;

      return matchesQuery && matchesCategory && matchesStatus;
    });
  }, [inventory, searchQuery, categoryFilter, statusFilter]);

  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    categoryFilter !== "ALL" ||
    statusFilter !== "ALL";

  const resetFilters = () => {
    setSearchQuery("");
    setCategoryFilter("ALL");
    setStatusFilter("ALL");
    if (searchParams.has("q")) {
      setSearchParams({});
    }
  };

  const openModal = () => {
    setFormState(INITIAL_FORM);
    setFormErrors({});
    setIsModalOpen(true);
  };

  const closeModal = () => {
    setIsModalOpen(false);
    setFormErrors({});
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

  const handleSubmit = (event) => {
    event.preventDefault();
    const errors = validateInventoryForm(formState);
    if (Object.keys(errors).length > 0) {
      setFormErrors(errors);
      return;
    }

    const created = addDemoInventoryItem(formState);
    setSuccessMessage(
      `Temporary demonstration inventory item "${created.supplyName}" (${created.id}) added to session memory. Real stock persistence will be added in later backend phases.`
    );
    closeModal();
  };

  const columns = [
    {
      key: "supplyName",
      header: "Supply Name",
      render: (row) => (
        <div>
          <div style={{ fontWeight: 600 }}>{row.supplyName}</div>
          <div style={{ fontSize: "12px", color: "var(--color-text-muted)" }}>
            {row.warehouse}
          </div>
        </div>
      ),
    },
    { key: "category", header: "Category" },
    {
      key: "availableQuantity",
      header: "Available Qty",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.availableQuantity.toLocaleString()}
        </span>
      ),
    },
    {
      key: "reservedQuantity",
      header: "Reserved Qty",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.reservedQuantity.toLocaleString()}
        </span>
      ),
    },
    { key: "unit", header: "Unit" },
    { key: "lastUpdated", header: "Last Updated" },
    {
      key: "stockStatus",
      header: "Stock Status",
      render: (row) => <StatusBadge status={row.stockStatus} />,
    },
  ];

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h2 className={workspace.heading}>Inventory</h2>
          <p className={workspace.subheading}>
            Inspect warehouse relief stock levels across winter distribution
            depots.
          </p>
        </div>

        <button
          type="button"
          onClick={openModal}
          className={workspace.primaryButton}
        >
          <PlusIcon size={15} />
          <span>Add Inventory</span>
        </button>
      </div>

      <DemoNotice
        title="Sample Inventory Workspace"
        message="All inventory rows and stock counts are demonstration records. Real-time stock deductions and backend database synchronization are not implemented in Part 2."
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

      <section className={workspace.metricsGrid} aria-label="Inventory overview">
        <MetricCard
          label="Tracked Supply Lines"
          value={metrics.totalSkus}
          caption="Demonstration depot catalog"
        />
        <MetricCard
          label="Available Units"
          value={metrics.totalAvailable.toLocaleString()}
          caption="Unallocated sample stock"
        />
        <MetricCard
          label="Reserved Units"
          value={metrics.totalReserved.toLocaleString()}
          caption="Earmarked in sample queue"
        />
        <MetricCard
          label="Stock Alerts"
          value={metrics.alertCount}
          caption="Low Stock or Critical items"
        />
      </section>

      <section className={workspace.filterPanel} aria-label="Inventory filters">
        <SearchBar
          id="inventory-search"
          label="Search supply or depot"
          value={searchQuery}
          onChange={setSearchQuery}
          placeholder="Search Thermal Wool Blankets or Jammu..."
        />

        <FilterDropdown
          id="inventory-category"
          label="Category"
          value={categoryFilter}
          onChange={setCategoryFilter}
          options={RELIEF_CATEGORIES}
          allLabel="All categories"
        />

        <FilterDropdown
          id="inventory-status"
          label="Stock Status"
          value={statusFilter}
          onChange={setStatusFilter}
          options={STOCK_STATUS_OPTIONS}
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
        rows={filteredInventory}
        emptyTitle="No inventory items match your filters"
        emptyDescription="Adjust the search query, category, or stock status filter."
        emptyActionLabel={hasActiveFilters ? "Reset filters" : undefined}
        onEmptyAction={hasActiveFilters ? resetFilters : undefined}
      />

      <Modal
        isOpen={isModalOpen}
        onClose={closeModal}
        title="Add Inventory Item (Demo)"
        description="Adds a temporary demonstration supply record in browser session memory only."
        footer={
          <>
            <button
              type="button"
              onClick={closeModal}
              className={workspace.secondaryButton}
            >
              Cancel
            </button>
            <button
              type="submit"
              form="add-inventory-form"
              className={workspace.primaryButton}
            >
              Add Sample Supply
            </button>
          </>
        }
      >
        <form
          id="add-inventory-form"
          onSubmit={handleSubmit}
          className={workspace.formGrid}
          noValidate
        >
          <FormField
            id="inv-name"
            label="Supply name"
            required
            error={formErrors.supplyName}
          >
            <input
              id="inv-name"
              type="text"
              value={formState.supplyName}
              onChange={(e) => updateField("supplyName", e.target.value)}
              placeholder="e.g., Insulated Sleeping Bags"
              aria-invalid={Boolean(formErrors.supplyName)}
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
                {RELIEF_CATEGORIES.map((category) => (
                  <option key={category} value={category}>
                    {category}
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
              label="Available quantity"
              required
              error={formErrors.availableQuantity}
            >
              <input
                id="inv-available"
                type="number"
                min="0"
                step="1"
                value={formState.availableQuantity}
                onChange={(e) => updateField("availableQuantity", e.target.value)}
                placeholder="e.g., 400"
                aria-invalid={Boolean(formErrors.availableQuantity)}
              />
            </FormField>

            <FormField
              id="inv-reserved"
              label="Reserved quantity"
              error={formErrors.reservedQuantity}
            >
              <input
                id="inv-reserved"
                type="number"
                min="0"
                step="1"
                value={formState.reservedQuantity}
                onChange={(e) => updateField("reservedQuantity", e.target.value)}
                aria-invalid={Boolean(formErrors.reservedQuantity)}
              />
            </FormField>
          </div>

          <FormField
            id="inv-warehouse"
            label="Warehouse / depot"
            required
            error={formErrors.warehouse}
          >
            <input
              id="inv-warehouse"
              type="text"
              value={formState.warehouse}
              onChange={(e) => updateField("warehouse", e.target.value)}
              placeholder="e.g., Central Hub - Chandigarh"
              aria-invalid={Boolean(formErrors.warehouse)}
            />
          </FormField>
        </form>
      </Modal>
    </div>
  );
}
