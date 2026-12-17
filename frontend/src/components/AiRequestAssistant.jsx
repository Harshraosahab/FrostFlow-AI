import { useState } from "react";
import { CATEGORY_OPTIONS, PRIORITY_OPTIONS } from "../data/constants";
import {
  classifyAndCreateRequest,
  classifyRequestMessage,
} from "../services/aiService";
import workspace from "../styles/Workspace.module.css";
import styles from "./AiRequestAssistant.module.css";
import { FormField } from "./FormField";
import { AlertIcon } from "./Icons";
import { LoadingState } from "./LoadingState";
import { PriorityBadge } from "./PriorityBadge";

function generateIdempotencyKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `ai-req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function getSuggestedQuantityAndUnit(classification) {
  const numericItems = (classification.items || []).filter(
    (item) => typeof item.quantity === "number" && item.quantity > 0
  );
  if (numericItems.length === 0) {
    return { quantity: "", unit: "units" };
  }
  if (numericItems.length === 1) {
    return {
      quantity: String(numericItems[0].quantity),
      unit: numericItems[0].unit || "units",
    };
  }
  const totalQty = numericItems.reduce((sum, item) => sum + item.quantity, 0);
  return { quantity: String(totalQty), unit: "units" };
}

export function AiRequestAssistant({ onRequestCreated }) {
  const [message, setMessage] = useState("");
  const [messageError, setMessageError] = useState("");
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [analyzeError, setAnalyzeError] = useState("");

  const [classification, setClassification] = useState(null);
  const [idempotencyKey, setIdempotencyKey] = useState(null);

  const [draft, setDraft] = useState({
    requester_name: "Field Intake",
    location: "",
    category: "blankets",
    quantity: "",
    unit: "units",
    priority: "medium",
    description: "",
  });
  const [draftErrors, setDraftErrors] = useState({});
  const [saveError, setSaveError] = useState("");
  const [isSaving, setIsSaving] = useState(false);

  const handleAnalyze = async (event) => {
    event.preventDefault();
    const trimmed = message.trim();
    if (trimmed.length < 5) {
      setMessageError(
        "Enter a relief request message (at least 5 characters) to analyze."
      );
      return;
    }

    setMessageError("");
    setAnalyzeError("");
    setSaveError("");
    setDraftErrors({});
    setIsAnalyzing(true);

    try {
      const result = await classifyRequestMessage(message);
      const suggested = getSuggestedQuantityAndUnit(result);
      setClassification(result);
      setIdempotencyKey(generateIdempotencyKey());
      setDraft({
        requester_name: "Field Intake",
        location: result.location || "",
        category: result.primary_db_category || "other",
        quantity: suggested.quantity,
        unit: suggested.unit,
        priority: result.priority_level || "medium",
        description: result.original_message.trim(),
      });
    } catch (error) {
      setAnalyzeError(error.message || "Unable to analyze relief request.");
      setClassification(null);
    } finally {
      setIsAnalyzing(false);
    }
  };

  const updateDraft = (field, value) => {
    setDraft((prev) => ({ ...prev, [field]: value }));
    if (draftErrors[field]) {
      setDraftErrors((prev) => {
        const next = { ...prev };
        delete next[field];
        return next;
      });
    }
  };

  const validateDraft = () => {
    const errors = {};
    if (!draft.requester_name.trim() || draft.requester_name.trim().length < 2) {
      errors.requester_name = "Requester name must be at least 2 characters.";
    }
    if (!draft.location.trim() || draft.location.trim().length < 2) {
      errors.location = "Provide a verified location before saving.";
    }
    const qty = Number(draft.quantity);
    if (!draft.quantity || !Number.isInteger(qty) || qty <= 0) {
      errors.quantity = "Provide a positive whole number quantity before saving.";
    }
    if (!draft.unit.trim()) {
      errors.unit = "Unit is required.";
    }
    if (!draft.description.trim() || draft.description.trim().length < 5) {
      errors.description = "Description must be at least 5 characters.";
    }
    return errors;
  };

  const handleSaveRequest = async (event) => {
    event.preventDefault();
    if (!classification) {
      return;
    }

    const errors = validateDraft();
    if (Object.keys(errors).length > 0) {
      setDraftErrors(errors);
      return;
    }

    setIsSaving(true);
    setSaveError("");

    try {
      const response = await classifyAndCreateRequest(
        {
          message: classification.original_message,
          requester_name: draft.requester_name.trim(),
          location: draft.location.trim(),
          category: draft.category,
          quantity: Number(draft.quantity),
          unit: draft.unit.trim(),
          priority: draft.priority,
          description: draft.description.trim(),
        },
        idempotencyKey
      );

      setClassification(null);
      setMessage("");
      setIdempotencyKey(null);
      setDraftErrors({});
      if (onRequestCreated) {
        await onRequestCreated(response);
      }
    } catch (error) {
      setSaveError(error.message || "Failed to save classified relief request.");
    } finally {
      setIsSaving(false);
    }
  };

  const handleClear = () => {
    setMessage("");
    setMessageError("");
    setAnalyzeError("");
    setSaveError("");
    setClassification(null);
    setDraftErrors({});
    setIdempotencyKey(null);
  };

  const confidencePercent = classification
    ? Math.round(classification.confidence * 100)
    : 0;

  return (
    <section
      className={styles.assistantCard}
      aria-labelledby="ai-assistant-heading"
    >
      <div className={styles.header}>
        <div>
          <h3 id="ai-assistant-heading" className={styles.title}>
            AI Relief Request Assistant
          </h3>
          <p className={styles.subtitle}>
            Paste an unstructured relief message to extract categories, item
            quantities, location, and urgency before saving to MongoDB.
          </p>
        </div>
        <span className={styles.methodTag}>Hybrid NLP Classifier</span>
      </div>

      <form onSubmit={handleAnalyze} className={styles.inputSection} noValidate>
        <label htmlFor="ai-message-input" className={styles.inputLabel}>
          Unstructured relief request message
        </label>
        <textarea
          id="ai-message-input"
          rows={3}
          value={message}
          onChange={(e) => {
            setMessage(e.target.value);
            if (messageError) {
              setMessageError("");
            }
          }}
          placeholder="Example: We urgently need 50 blankets and 100 food packets for families staying at a shelter in Ludhiana."
          className={styles.textarea}
          aria-invalid={Boolean(messageError)}
        />
        {messageError ? (
          <p className={styles.fieldError} role="alert">
            {messageError}
          </p>
        ) : null}

        <div className={styles.actionBar}>
          <button
            type="submit"
            disabled={isAnalyzing}
            className={workspace.primaryButton}
          >
            {isAnalyzing ? "Analyzing..." : "Analyze Request"}
          </button>
          {message || classification ? (
            <button
              type="button"
              onClick={handleClear}
              disabled={isAnalyzing || isSaving}
              className={workspace.secondaryButton}
            >
              Clear
            </button>
          ) : null}
        </div>
      </form>

      {isAnalyzing ? (
        <LoadingState message="Analyzing relief message with hybrid classifier..." />
      ) : null}

      {analyzeError ? (
        <div className={workspace.formErrorBanner} role="alert">
          {analyzeError}
        </div>
      ) : null}

      {classification ? (
        <div className={styles.resultPanel} aria-label="Classification results">
          <div className={styles.resultHeader}>
            <div className={styles.resultTitleGroup}>
              <h4 className={styles.resultTitle}>Extracted Classification</h4>
              <span className={styles.confidencePill}>
                {confidencePercent}% confidence
              </span>
            </div>
            <span className={styles.methodMeta}>
              Method: <code>{classification.classification_method}</code>
            </span>
          </div>

          {classification.needs_review ? (
            <div className={styles.reviewWarning} role="alert">
              <span className={styles.warningIcon}>
                <AlertIcon size={16} />
              </span>
              <div>
                <div className={styles.warningTitle}>
                  Human review recommended before saving
                </div>
                <ul className={styles.warningList}>
                  {classification.review_reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              </div>
            </div>
          ) : null}

          <dl className={styles.summaryGrid}>
            <div className={styles.summaryItem}>
              <dt>Detected Category</dt>
              <dd>{classification.category}</dd>
            </div>
            <div className={styles.summaryItem}>
              <dt>Extracted Location</dt>
              <dd>
                {classification.location || (
                  <span className={styles.missingValue}>Not identified</span>
                )}
              </dd>
            </div>
            <div className={styles.summaryItem}>
              <dt>Assessed Priority</dt>
              <dd>
                <PriorityBadge priority={classification.priority} />
              </dd>
            </div>
            <div className={styles.summaryItem}>
              <dt>Extracted Items</dt>
              <dd>
                {classification.items.length > 0 ? (
                  <ul className={styles.itemsList}>
                    {classification.items.map((item, idx) => (
                      <li key={`${item.category}-${idx}`}>
                        <span>{item.item_name}:</span>{" "}
                        <strong>
                          {item.quantity !== null
                            ? `${item.quantity} ${item.unit}`
                            : "Quantity unspecified"}
                        </strong>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <span className={styles.missingValue}>
                    No items extracted
                  </span>
                )}
              </dd>
            </div>
          </dl>

          <form
            onSubmit={handleSaveRequest}
            className={styles.reviewForm}
            noValidate
          >
            <div className={styles.reviewFormHeader}>
              Review or adjust extracted fields before saving to MongoDB
            </div>

            {saveError ? (
              <div className={workspace.formErrorBanner} role="alert">
                {saveError}
              </div>
            ) : null}

            <div className={styles.reviewGrid}>
              <FormField
                id="ai-requester"
                label="Requester name"
                required
                error={draftErrors.requester_name}
              >
                <input
                  id="ai-requester"
                  type="text"
                  value={draft.requester_name}
                  onChange={(e) => updateDraft("requester_name", e.target.value)}
                  aria-invalid={Boolean(draftErrors.requester_name)}
                />
              </FormField>

              <FormField
                id="ai-location"
                label="Location"
                required
                error={draftErrors.location}
              >
                <input
                  id="ai-location"
                  type="text"
                  value={draft.location}
                  onChange={(e) => updateDraft("location", e.target.value)}
                  placeholder="Enter city, district, or shelter name"
                  aria-invalid={Boolean(draftErrors.location)}
                />
              </FormField>

              <FormField id="ai-category" label="Database category" required>
                <select
                  id="ai-category"
                  value={draft.category}
                  onChange={(e) => updateDraft("category", e.target.value)}
                >
                  {CATEGORY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </FormField>

              <FormField id="ai-priority" label="Priority" required>
                <select
                  id="ai-priority"
                  value={draft.priority}
                  onChange={(e) => updateDraft("priority", e.target.value)}
                >
                  {PRIORITY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </FormField>

              <FormField
                id="ai-quantity"
                label="Quantity"
                required
                error={draftErrors.quantity}
              >
                <input
                  id="ai-quantity"
                  type="number"
                  min="1"
                  step="1"
                  value={draft.quantity}
                  onChange={(e) => updateDraft("quantity", e.target.value)}
                  placeholder="Enter numeric quantity"
                  aria-invalid={Boolean(draftErrors.quantity)}
                />
              </FormField>

              <FormField
                id="ai-unit"
                label="Unit"
                required
                error={draftErrors.unit}
              >
                <input
                  id="ai-unit"
                  type="text"
                  value={draft.unit}
                  onChange={(e) => updateDraft("unit", e.target.value)}
                  aria-invalid={Boolean(draftErrors.unit)}
                />
              </FormField>
            </div>

            <FormField
              id="ai-description"
              label="Request description"
              required
              error={draftErrors.description}
            >
              <textarea
                id="ai-description"
                rows={2}
                value={draft.description}
                onChange={(e) => updateDraft("description", e.target.value)}
                aria-invalid={Boolean(draftErrors.description)}
              />
            </FormField>

            <div className={styles.saveBar}>
              <button
                type="submit"
                disabled={isSaving}
                className={workspace.primaryButton}
              >
                {isSaving ? "Saving..." : "Save Relief Request"}
              </button>
              <span className={styles.saveHint}>
                Analyzing does not save automatically. Review fields above and
                click Save to store in MongoDB.
              </span>
            </div>
          </form>
        </div>
      ) : null}
    </section>
  );
}
