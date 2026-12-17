import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { AiRequestAssistant } from "../components/AiRequestAssistant";
import { DataTable } from "../components/DataTable";
import { ErrorState } from "../components/ErrorState";
import { FilterDropdown } from "../components/FilterDropdown";
import { FormField } from "../components/FormField";
import { PlusIcon } from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import { PriorityBadge } from "../components/PriorityBadge";
import { SearchBar } from "../components/SearchBar";
import { StatusBadge } from "../components/StatusBadge";
import {
  CATEGORY_OPTIONS,
  PRIORITY_OPTIONS,
  REQUEST_STATUS_OPTIONS,
  formatCategory,
  formatDate,
  shortId,
} from "../data/constants";
import {
  createRequest,
  deleteRequest,
  fetchRequests,
  updateRequest,
} from "../services/requestsService";
import workspace from "../styles/Workspace.module.css";

const PAGE_SIZE = 8;

const INITIAL_FORM = {
  requester_name: "",
  location: "",
  category: "blankets",
  quantity: "",
  unit: "units",
  priority: "high",
  status: "pending",
  description: "",
};

function validateRequestForm(form) {
  const errors = {};
  if (!form.requester_name.trim() || form.requester_name.trim().length < 2) {
    errors.requester_name = "Requester name must be at least 2 characters.";
  }
  if (!form.location.trim() || form.location.trim().length < 2) {
    errors.location = "Location must be at least 2 characters.";
  }
  const qty = Number(form.quantity);
  if (!form.quantity || !Number.isInteger(qty) || qty <= 0) {
    errors.quantity = "Enter a positive whole number quantity.";
  }
  if (!form.unit.trim()) {
    errors.unit = "Unit is required.";
  }
  if (!form.description.trim() || form.description.trim().length < 5) {
    errors.description = "Provide a description (at least 5 characters).";
  }
  return errors;
}

export function ReliefRequestsPage() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [requests, setRequests] = useState([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);

  const [searchQuery, setSearchQuery] = useState(searchParams.get("q") || "");
  const [priorityFilter, setPriorityFilter] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [currentPage, setCurrentPage] = useState(1);

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingRequest, setEditingRequest] = useState(null);
  const [formState, setFormState] = useState(INITIAL_FORM);
  const [formErrors, setFormErrors] = useState({});
  const [submitError, setSubmitError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [deletingRequest, setDeletingRequest] = useState(null);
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

  const loadRequests = useCallback(
    async (signal) => {
      setIsLoading(true);
      setLoadError(null);
      try {
        const payload = await fetchRequests(
          {
            search: searchQuery.trim() || undefined,
            priority: priorityFilter,
            status: statusFilter,
            category: categoryFilter,
            limit: PAGE_SIZE,
            offset: (currentPage - 1) * PAGE_SIZE,
          },
          { signal }
        );
        setRequests(payload.items || []);
        setTotal(payload.total ?? 0);
      } catch (error) {
        if (error.code === "request_aborted") {
          return;
        }
        setLoadError(error.message || "Unable to load relief requests.");
      } finally {
        setIsLoading(false);
      }
    },
    [searchQuery, priorityFilter, statusFilter, categoryFilter, currentPage]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadRequests(controller.signal);
    return () => controller.abort();
  }, [loadRequests]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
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

  const openCreateModal = () => {
    setEditingRequest(null);
    setFormState(INITIAL_FORM);
    setFormErrors({});
    setSubmitError("");
    setIsModalOpen(true);
  };

  const openEditModal = (row) => {
    setEditingRequest(row);
    setFormState({
      requester_name: row.requester_name,
      location: row.location,
      category: row.category,
      quantity: String(row.quantity),
      unit: row.unit,
      priority: row.priority,
      status: row.status,
      description: row.description,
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
    setEditingRequest(null);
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
    const errors = validateRequestForm(formState);
    if (Object.keys(errors).length > 0) {
      setFormErrors(errors);
      return;
    }

    setIsSubmitting(true);
    setSubmitError("");

    const basePayload = {
      requester_name: formState.requester_name.trim(),
      location: formState.location.trim(),
      category: formState.category,
      quantity: Number(formState.quantity),
      unit: formState.unit.trim(),
      priority: formState.priority,
      description: formState.description.trim(),
    };

    try {
      if (editingRequest) {
        const updated = await updateRequest(editingRequest.id, {
          ...basePayload,
          status: formState.status,
        });
        setSuccessMessage(
          `Relief request ${shortId(updated.id)} (${updated.location}) updated in MongoDB.`
        );
      } else {
        const created = await createRequest(basePayload);
        setSuccessMessage(
          `Relief request ${shortId(created.id)} created for ${created.location} and saved to MongoDB.`
        );
        setCurrentPage(1);
      }
      setIsModalOpen(false);
      setEditingRequest(null);
      await loadRequests();
    } catch (error) {
      setSubmitError(error.message || "Failed to save relief request.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deletingRequest) {
      return;
    }
    setIsDeleting(true);
    setDeleteError("");
    try {
      await deleteRequest(deletingRequest.id);
      setSuccessMessage(
        `Relief request ${shortId(deletingRequest.id)} deleted from MongoDB.`
      );
      setDeletingRequest(null);
      if (requests.length === 1 && currentPage > 1) {
        setCurrentPage((p) => p - 1);
      } else {
        await loadRequests();
      }
    } catch (error) {
      setDeleteError(error.message || "Failed to delete relief request.");
    } finally {
      setIsDeleting(false);
    }
  };

  const columns = [
    {
      key: "id",
      header: "Request ID",
      render: (row) => (
        <span className={workspace.monoId} title={row.id}>
          {shortId(row.id)}
        </span>
      ),
    },
    { key: "requester_name", header: "Requester" },
    { key: "location", header: "Location" },
    {
      key: "category",
      header: "Category",
      render: (row) => formatCategory(row.category),
    },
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
    {
      key: "created_at",
      header: "Created",
      render: (row) => formatDate(row.created_at),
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
              setDeletingRequest(row);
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
          <h2 className={workspace.heading}>Relief Requests</h2>
          <p className={workspace.subheading}>
            Create, filter, update, and manage winter relief requests persisted
            in MongoDB.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreateModal}
          className={workspace.primaryButton}
        >
          <PlusIcon size={15} />
          <span>Create Relief Request</span>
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

      <AiRequestAssistant
        onRequestCreated={async (result) => {
          const created = result.request;
          setSuccessMessage(
            `AI-assisted request ${shortId(created.id)} created for ${created.location} (${created.quantity} ${created.unit}) and saved to MongoDB.`
          );
          setCurrentPage(1);
          await loadRequests();
        }}
      />

      <section className={workspace.filterPanel} aria-label="Request filters">
        <SearchBar
          id="request-search"
          label="Search ID, requester, or location"
          value={searchQuery}
          onChange={(val) => {
            setSearchQuery(val);
            setCurrentPage(1);
          }}
          placeholder="Search location, requester, or ID..."
        />

        <FilterDropdown
          id="priority-filter"
          label="Priority"
          value={priorityFilter}
          onChange={(val) => {
            setPriorityFilter(val);
            setCurrentPage(1);
          }}
          options={PRIORITY_OPTIONS}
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
          options={REQUEST_STATUS_OPTIONS}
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
        <LoadingState message="Loading relief requests from backend..." />
      ) : loadError ? (
        <ErrorState
          title="Unable to Load Relief Requests"
          message={loadError}
          actionLabel="Retry"
          onRetry={() => loadRequests()}
        />
      ) : (
        <>
          <DataTable
            columns={columns}
            rows={requests}
            emptyTitle={
              hasActiveFilters
                ? "No relief requests match your filters"
                : "No relief requests in database"
            }
            emptyDescription={
              hasActiveFilters
                ? "Try clearing the search query or changing the priority, status, or category filter."
                : "Click Create Relief Request to submit your first winter relief request."
            }
            emptyActionLabel={
              hasActiveFilters ? "Reset filters" : "Create Relief Request"
            }
            onEmptyAction={hasActiveFilters ? resetFilters : openCreateModal}
          />

          {total > 0 ? (
            <div className={workspace.pagination}>
              <span>
                Showing {(currentPage - 1) * PAGE_SIZE + 1}–
                {Math.min(currentPage * PAGE_SIZE, total)} of {total} requests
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
        title={editingRequest ? "Edit Relief Request" : "Create Relief Request"}
        description={
          editingRequest
            ? `Update fields for request ${shortId(editingRequest.id)}.`
            : "Submit a new winter relief request to MongoDB."
        }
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
              form="relief-request-form"
              disabled={isSubmitting}
              className={workspace.primaryButton}
            >
              {isSubmitting
                ? "Saving..."
                : editingRequest
                ? "Save Changes"
                : "Submit Request"}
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
          id="relief-request-form"
          onSubmit={handleSubmit}
          className={workspace.formGrid}
          noValidate
        >
          <FormField
            id="req-requester"
            label="Requester name"
            required
            error={formErrors.requester_name}
          >
            <input
              id="req-requester"
              type="text"
              value={formState.requester_name}
              onChange={(e) => updateField("requester_name", e.target.value)}
              placeholder="e.g., Highland Aid Shelter"
              aria-invalid={Boolean(formErrors.requester_name)}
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
              placeholder="e.g., Leh District, Sector 4"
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
              >
                {CATEGORY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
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
              >
                {PRIORITY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </FormField>
          </div>

          <div className={workspace.formRow}>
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
              id="req-unit"
              label="Unit"
              required
              error={formErrors.unit}
            >
              <input
                id="req-unit"
                type="text"
                value={formState.unit}
                onChange={(e) => updateField("unit", e.target.value)}
                placeholder="e.g., units, kits, packs"
                aria-invalid={Boolean(formErrors.unit)}
              />
            </FormField>
          </div>

          {editingRequest ? (
            <FormField id="req-status" label="Status" required>
              <select
                id="req-status"
                value={formState.status}
                onChange={(e) => updateField("status", e.target.value)}
              >
                {REQUEST_STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </FormField>
          ) : null}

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

      <Modal
        isOpen={Boolean(deletingRequest)}
        onClose={() => !isDeleting && setDeletingRequest(null)}
        title="Delete Relief Request"
        description="This permanently removes the record from MongoDB."
        footer={
          <>
            <button
              type="button"
              onClick={() => setDeletingRequest(null)}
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
              {isDeleting ? "Deleting..." : "Delete Request"}
            </button>
          </>
        }
      >
        {deleteError ? (
          <div className={workspace.formErrorBanner} role="alert">
            {deleteError}
          </div>
        ) : null}
        {deletingRequest ? (
          <p style={{ fontSize: "13.5px", color: "var(--color-text-secondary)" }}>
            Are you sure you want to delete request{" "}
            <strong className={workspace.monoId}>{shortId(deletingRequest.id)}</strong>{" "}
            from <strong>{deletingRequest.requester_name}</strong> ({deletingRequest.location})?
          </p>
        ) : null}
      </Modal>
    </div>
  );
}
