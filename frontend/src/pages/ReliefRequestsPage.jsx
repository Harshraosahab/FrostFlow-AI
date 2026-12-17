import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DataTable } from "../components/DataTable";
import { DemoNotice } from "../components/DemoNotice";
import { FilterDropdown } from "../components/FilterDropdown";
import { FormField } from "../components/FormField";
import { PlusIcon } from "../components/Icons";
import { Modal } from "../components/Modal";
import { PriorityBadge } from "../components/PriorityBadge";
import { SearchBar } from "../components/SearchBar";
import { StatusBadge } from "../components/StatusBadge";
import { useDemoOperations } from "../context/DemoOperationsContext";
import {
  PRIORITY_LEVELS,
  RELIEF_CATEGORIES,
  REQUEST_STATUSES,
} from "../data/demoData";
import workspace from "../styles/Workspace.module.css";

const PAGE_SIZE = 6;

const INITIAL_FORM = {
  requesterName: "",
  location: "",
  category: "Blankets",
  quantity: "",
  priority: "High",
  description: "",
};

function validateRequestForm(form) {
  const errors = {};
  if (!form.requesterName.trim()) {
    errors.requesterName = "Requester name is required.";
  }
  if (!form.location.trim()) {
    errors.location = "Location is required.";
  }
  if (!form.category) {
    errors.category = "Select a relief category.";
  }
  const qty = Number(form.quantity);
  if (!form.quantity || !Number.isInteger(qty) || qty <= 0) {
    errors.quantity = "Enter a positive whole number quantity.";
  }
  if (!form.priority) {
    errors.priority = "Select a priority level.";
  }
  if (!form.description.trim() || form.description.trim().length < 10) {
    errors.description = "Provide a brief description (at least 10 characters).";
  }
  return errors;
}

export function ReliefRequestsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { requests, addDemoRequest } = useDemoOperations();

  const [searchQuery, setSearchQuery] = useState(searchParams.get("q") || "");
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [currentPage, setCurrentPage] = useState(1);

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [formState, setFormState] = useState(INITIAL_FORM);
  const [formErrors, setFormErrors] = useState({});
  const [successMessage, setSuccessMessage] = useState("");

  useEffect(() => {
    const paramQuery = searchParams.get("q");
    if (paramQuery !== null && paramQuery !== searchQuery) {
      setSearchQuery(paramQuery);
      setCurrentPage(1);
    }
  }, [searchParams]);

  const filteredRequests = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return requests.filter((req) => {
      const matchesQuery =
        !query ||
        req.id.toLowerCase().includes(query) ||
        req.location.toLowerCase().includes(query) ||
        req.requesterName.toLowerCase().includes(query);

      const matchesPriority =
        priorityFilter === "ALL" || req.priority === priorityFilter;
      const matchesStatus =
        statusFilter === "ALL" || req.status === statusFilter;
      const matchesCategory =
        categoryFilter === "ALL" || req.category === categoryFilter;

      return matchesQuery && matchesPriority && matchesStatus && matchesCategory;
    });
  }, [requests, searchQuery, priorityFilter, statusFilter, categoryFilter]);

  const totalPages = Math.max(1, Math.ceil(filteredRequests.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);
  const paginatedRows = useMemo(() => {
    const start = (safePage - 1) * PAGE_SIZE;
    return filteredRequests.slice(start, start + PAGE_SIZE);
  }, [filteredRequests, safePage]);

  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    priorityFilter !== "ALL" ||
    statusFilter !== "ALL" ||
    categoryFilter !== "ALL";

  const resetFilters = () => {
    setSearchQuery("");
    setPriorityFilter("ALL");
    setStatusFilter("ALL");
    setCategoryFilter("ALL");
    setCurrentPage(1);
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
    const errors = validateRequestForm(formState);
    if (Object.keys(errors).length > 0) {
      setFormErrors(errors);
      return;
    }

    const created = addDemoRequest(formState);
    setSuccessMessage(
      `Temporary demonstration request ${created.id} added for ${created.location}. It is stored in browser session memory only and is not saved to the backend yet.`
    );
    setCurrentPage(1);
    closeModal();
  };

  const columns = [
    {
      key: "id",
      header: "Request ID",
      render: (row) => <span className={workspace.monoId}>{row.id}</span>,
    },
    { key: "requesterName", header: "Requester" },
    { key: "location", header: "Location" },
    { key: "category", header: "Category" },
    {
      key: "quantity",
      header: "Quantity",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>
          {row.quantity.toLocaleString()} {row.unit}
        </span>
      ),
    },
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

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h2 className={workspace.heading}>Relief Requests</h2>
          <p className={workspace.subheading}>
            Review regional winter aid submissions, filter by urgency, and test
            demonstration request intake.
          </p>
        </div>

        <button
          type="button"
          onClick={openModal}
          className={workspace.primaryButton}
        >
          <PlusIcon size={15} />
          <span>Create Relief Request</span>
        </button>
      </div>

      <DemoNotice
        title="Sample Requests Workspace"
        message="Records shown below are fictional demonstration data. New requests created in Part 2 are temporary frontend session entries and are not saved to the backend yet."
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

      <section className={workspace.filterPanel} aria-label="Request filters">
        <SearchBar
          id="request-search"
          label="Search ID or location"
          value={searchQuery}
          onChange={(val) => {
            setSearchQuery(val);
            setCurrentPage(1);
          }}
          placeholder="Search REQ-2041 or Leh District..."
        />

        <FilterDropdown
          id="priority-filter"
          label="Priority"
          value={priorityFilter}
          onChange={(val) => {
            setPriorityFilter(val);
            setCurrentPage(1);
          }}
          options={PRIORITY_LEVELS}
          allLabel="All priorities"
        />

        <FilterDropdown
          id="status-filter"
          label="Status"
          value={statusFilter}
          onChange={(val) => {
            setStatusFilter(val);
            setCurrentPage(1);
          }}
          options={REQUEST_STATUSES}
          allLabel="All statuses"
        />

        <FilterDropdown
          id="category-filter"
          label="Category"
          value={categoryFilter}
          onChange={(val) => {
            setCategoryFilter(val);
            setCurrentPage(1);
          }}
          options={RELIEF_CATEGORIES}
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

      <DataTable
        columns={columns}
        rows={paginatedRows}
        emptyTitle="No relief requests match your filters"
        emptyDescription="Try clearing the search query or changing the priority, status, or category filter."
        emptyActionLabel={hasActiveFilters ? "Reset filters" : undefined}
        onEmptyAction={hasActiveFilters ? resetFilters : undefined}
      />

      {filteredRequests.length > 0 ? (
        <div className={workspace.pagination}>
          <span>
            Showing {(safePage - 1) * PAGE_SIZE + 1}–
            {Math.min(safePage * PAGE_SIZE, filteredRequests.length)} of{" "}
            {filteredRequests.length} sample requests
          </span>
          <div className={workspace.paginationButtons}>
            <button
              type="button"
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={safePage <= 1}
              className={workspace.secondaryButton}
            >
              Previous
            </button>
            <span>
              Page {safePage} of {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              disabled={safePage >= totalPages}
              className={workspace.secondaryButton}
            >
              Next
            </button>
          </div>
        </div>
      ) : null}

      <Modal
        isOpen={isModalOpen}
        onClose={closeModal}
        title="Create Relief Request (Demo)"
        description="Creates a temporary frontend demonstration record. Not persisted to the backend in Part 2."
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
              form="create-request-form"
              className={workspace.primaryButton}
            >
              Add Demo Request
            </button>
          </>
        }
      >
        <form
          id="create-request-form"
          onSubmit={handleSubmit}
          className={workspace.formGrid}
          noValidate
        >
          <FormField
            id="req-requester"
            label="Requester name"
            required
            error={formErrors.requesterName}
          >
            <input
              id="req-requester"
              type="text"
              value={formState.requesterName}
              onChange={(e) => updateField("requesterName", e.target.value)}
              placeholder="e.g., Highland Aid Shelter"
              aria-invalid={Boolean(formErrors.requesterName)}
            />
          </FormField>

          <FormField
            id="req-location"
            label="Location"
            required
            error={formErrors.location}
          >
            <input
              id="req-location"
              type="text"
              value={formState.location}
              onChange={(e) => updateField("location", e.target.value)}
              placeholder="e.g., Manali North Sector"
              aria-invalid={Boolean(formErrors.location)}
            />
          </FormField>

          <div className={workspace.formRow}>
            <FormField
              id="req-category"
              label="Relief category"
              required
              error={formErrors.category}
            >
              <select
                id="req-category"
                value={formState.category}
                onChange={(e) => updateField("category", e.target.value)}
                aria-invalid={Boolean(formErrors.category)}
              >
                {RELIEF_CATEGORIES.map((category) => (
                  <option key={category} value={category}>
                    {category}
                  </option>
                ))}
              </select>
            </FormField>

            <FormField
              id="req-priority"
              label="Priority"
              required
              error={formErrors.priority}
            >
              <select
                id="req-priority"
                value={formState.priority}
                onChange={(e) => updateField("priority", e.target.value)}
                aria-invalid={Boolean(formErrors.priority)}
              >
                {PRIORITY_LEVELS.map((priority) => (
                  <option key={priority} value={priority}>
                    {priority}
                  </option>
                ))}
              </select>
            </FormField>
          </div>

          <FormField
            id="req-quantity"
            label="Quantity"
            required
            error={formErrors.quantity}
          >
            <input
              id="req-quantity"
              type="number"
              min="1"
              step="1"
              value={formState.quantity}
              onChange={(e) => updateField("quantity", e.target.value)}
              placeholder="e.g., 150"
              aria-invalid={Boolean(formErrors.quantity)}
            />
          </FormField>

          <FormField
            id="req-description"
            label="Description"
            required
            error={formErrors.description}
          >
            <textarea
              id="req-description"
              value={formState.description}
              onChange={(e) => updateField("description", e.target.value)}
              placeholder="Describe winter conditions, household count, and urgent constraints..."
              aria-invalid={Boolean(formErrors.description)}
            />
          </FormField>
        </form>
      </Modal>
    </div>
  );
}
