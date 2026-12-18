import { useCallback, useEffect, useState } from "react";
import { DataTable } from "../components/DataTable";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import filterStyles from "../components/FilterDropdown.module.css";
import { AlertIcon, BellIcon, CloudIcon, InfoIcon, RefreshIcon } from "../components/Icons";
import { LoadingState } from "../components/LoadingState";
import { MetricCard } from "../components/MetricCard";
import { Modal } from "../components/Modal";
import { StatusBadge } from "../components/StatusBadge";
import { formatCategory, formatDate, formatDateTime } from "../data/constants";
import {
  createCloudSnapshot,
  fetchCloudSnapshot,
  fetchCloudStatus,
  fetchNotificationStatus,
  fetchProcessedSnapshot,
  fetchSnapshotProcessingStatus,
  listCloudSnapshots,
} from "../services/cloudService";
import workspace from "../styles/Workspace.module.css";
import styles from "./CloudSnapshotsPage.module.css";

const SOURCE_OPTIONS = [
  { value: "live", label: "Live Database" },
  { value: "demo", label: "Demonstration Dataset" },
];

const HISTORY_OPTIONS = [
  { value: "14", label: "Last 14 days" },
  { value: "30", label: "Last 30 days" },
  { value: "60", label: "Last 60 days" },
];

function formatBytes(bytes) {
  if (bytes === null || bytes === undefined || Number.isNaN(Number(bytes))) {
    return "—";
  }
  const value = Number(bytes);
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  return `${(value / (1024 * 1024)).toFixed(2)} MB`;
}

function formatSourceLabel(source) {
  if (source === "demonstration_dataset") return "Demonstration";
  if (source === "live_database") return "Live Database";
  return "Inspect details";
}

export function CloudSnapshotsPage() {
  const [cloudStatus, setCloudStatus] = useState(null);
  const [notificationStatus, setNotificationStatus] = useState(null);
  const [isStatusLoading, setIsStatusLoading] = useState(true);
  const [statusError, setStatusError] = useState(null);

  const [snapshots, setSnapshots] = useState([]);
  const [nextToken, setNextToken] = useState(null);
  const [truncated, setTruncated] = useState(false);
  const [isListLoading, setIsListLoading] = useState(false);
  const [listError, setListError] = useState(null);

  // Per-snapshot processing statuses fetched honestly from /processing-status.
  const [processingMap, setProcessingMap] = useState({});

  const [dataSource, setDataSource] = useState("live");
  const [historyDays, setHistoryDays] = useState("30");
  const [isUploading, setIsUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState(null);
  const [uploadError, setUploadError] = useState(null);

  const [selectedId, setSelectedId] = useState(null);
  const [activeTab, setActiveTab] = useState("raw");
  const [detailData, setDetailData] = useState(null);
  const [isDetailLoading, setIsDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState(null);

  const [processedData, setProcessedData] = useState(null);
  const [processingStatusInfo, setProcessingStatusInfo] = useState(null);
  const [isProcessedLoading, setIsProcessedLoading] = useState(false);
  const [processedError, setProcessedError] = useState(null);

  const loadSnapshotList = useCallback(
    async ({ token = null, append = false, signal } = {}) => {
      setIsListLoading(true);
      setListError(null);
      try {
        const params = { limit: 20 };
        if (token) {
          params.continuation_token = token;
        }
        const payload = await listCloudSnapshots(params, { signal });
        setSnapshots((prev) =>
          append ? [...prev, ...(payload.items || [])] : payload.items || []
        );
        setNextToken(payload.next_token || null);
        setTruncated(Boolean(payload.truncated));
      } catch (error) {
        if (error.code === "request_aborted") {
          return;
        }
        setListError(error.message || "Unable to list cloud snapshots from S3.");
      } finally {
        setIsListLoading(false);
      }
    },
    []
  );

  const loadStatusAndHistory = useCallback(
    async ({ signal } = {}) => {
      setIsStatusLoading(true);
      setStatusError(null);
      setListError(null);
      try {
        const [statusPayload, notifPayload] = await Promise.all([
          fetchCloudStatus({ signal }),
          fetchNotificationStatus({ signal }).catch(() => null),
        ]);
        setCloudStatus(statusPayload);
        setNotificationStatus(notifPayload);
        const s3Configured = Boolean(statusPayload?.services?.s3?.configured);
        if (
          statusPayload?.enabled &&
          statusPayload?.configuration_complete &&
          s3Configured
        ) {
          await loadSnapshotList({ signal });
        } else {
          setSnapshots([]);
          setNextToken(null);
          setTruncated(false);
          setProcessingMap({});
        }
      } catch (error) {
        if (error.code === "request_aborted") {
          return;
        }
        setStatusError(
          error.message || "Unable to load cloud integration status."
        );
      } finally {
        setIsStatusLoading(false);
      }
    },
    [loadSnapshotList]
  );

  useEffect(() => {
    const controller = new AbortController();
    loadStatusAndHistory({ signal: controller.signal });
    return () => controller.abort();
  }, [loadStatusAndHistory]);

  const checkProcessingStatus = useCallback(
    async (snapshotId, { loadProcessed = false } = {}) => {
      setProcessingMap((prev) => ({ ...prev, [snapshotId]: "processing" }));
      if (loadProcessed) {
        setIsProcessedLoading(true);
        setProcessedError(null);
      }
      try {
        const statusPayload = await fetchSnapshotProcessingStatus(snapshotId);
        setProcessingMap((prev) => ({
          ...prev,
          [snapshotId]: statusPayload.processing_status,
        }));
        if (loadProcessed) {
          setProcessingStatusInfo(statusPayload);
          if (statusPayload.processing_status === "completed") {
            const processed = await fetchProcessedSnapshot(snapshotId);
            setProcessedData(processed);
          } else {
            setProcessedData(null);
          }
        }
      } catch (error) {
        setProcessingMap((prev) => ({ ...prev, [snapshotId]: "failed" }));
        if (loadProcessed) {
          setProcessedData(null);
          setProcessingStatusInfo(null);
          setProcessedError(
            error.message || "Unable to check snapshot processing status."
          );
        }
      } finally {
        if (loadProcessed) {
          setIsProcessedLoading(false);
        }
      }
    },
    []
  );

  const isEnabled = Boolean(cloudStatus?.enabled);
  const isConfigComplete = Boolean(cloudStatus?.configuration_complete);
  const isS3Configured = Boolean(cloudStatus?.services?.s3?.configured);
  const canUseS3 = isEnabled && isConfigComplete && isS3Configured;

  const handleGenerateSnapshot = async () => {
    if (!canUseS3 || isUploading) {
      return;
    }
    setIsUploading(true);
    setUploadResult(null);
    setUploadError(null);
    try {
      const result = await createCloudSnapshot({
        source: dataSource,
        history_days: Number(historyDays),
      });
      if (result && result.status === "uploaded") {
        setUploadResult(result);
        // Raw upload succeeded; processing has NOT completed yet.
        setProcessingMap((prev) => ({ ...prev, [result.snapshot_id]: "pending" }));
        await loadSnapshotList();
      } else {
        setUploadError("Snapshot upload did not receive confirmation from S3.");
      }
    } catch (error) {
      setUploadError(
        error.message || "Snapshot upload failed. No object was confirmed in S3."
      );
    } finally {
      setIsUploading(false);
    }
  };

  const handleOpenDetails = async (snapshotId, initialTab = "raw") => {
    setSelectedId(snapshotId);
    setActiveTab(initialTab);
    setDetailData(null);
    setDetailError(null);
    setProcessedData(null);
    setProcessingStatusInfo(null);
    setProcessedError(null);

    setIsDetailLoading(true);
    try {
      const payload = await fetchCloudSnapshot(snapshotId);
      setDetailData(payload);
    } catch (error) {
      setDetailError(error.message || "Unable to retrieve raw snapshot details.");
    } finally {
      setIsDetailLoading(false);
    }

    await checkProcessingStatus(snapshotId, { loadProcessed: true });
  };

  const handleCloseDetails = () => {
    setSelectedId(null);
    setActiveTab("raw");
    setDetailData(null);
    setDetailError(null);
    setProcessedData(null);
    setProcessingStatusInfo(null);
    setProcessedError(null);
  };

  const columns = [
    {
      key: "snapshot_id",
      header: "Snapshot ID",
      render: (row) => (
        <div>
          <div className={styles.mono}>{row.snapshot_id}</div>
          <div className={styles.prefixTag}>raw: snapshots/raw/...</div>
        </div>
      ),
    },
    {
      key: "created_at",
      header: "Created (UTC)",
      render: (row) =>
        row.created_at
          ? formatDateTime(row.created_at)
          : row.last_modified
          ? formatDateTime(row.last_modified)
          : "—",
    },
    {
      key: "data_source",
      header: "Source",
      render: (row) =>
        row.data_source ? (
          <span
            className={`${styles.sourcePill} ${
              row.data_source === "demonstration_dataset"
                ? styles.sourceDemo
                : styles.sourceLive
            }`}
          >
            {formatSourceLabel(row.data_source)}
          </span>
        ) : (
          <span style={{ fontSize: 12, color: "var(--color-text-muted)" }}>
            Inspect details
          </span>
        ),
    },
    {
      key: "processing_status",
      header: "Processing",
      render: (row) => {
        const procStatus = processingMap[row.snapshot_id];
        if (!procStatus) {
          return <StatusBadge status="not_checked" labelOverride="Not Checked" />;
        }
        return <StatusBadge status={procStatus} />;
      },
    },
    {
      key: "size_bytes",
      header: "Raw Size",
      align: "right",
      render: (row) => (
        <span className={workspace.numeric}>{formatBytes(row.size_bytes)}</span>
      ),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      render: (row) => (
        <div className={styles.actionGroup}>
          <button
            type="button"
            className={styles.linkButton}
            onClick={() => checkProcessingStatus(row.snapshot_id)}
            disabled={processingMap[row.snapshot_id] === "processing"}
          >
            Check Status
          </button>
          <button
            type="button"
            className={styles.linkButton}
            onClick={() => handleOpenDetails(row.snapshot_id, "raw")}
          >
            View
          </button>
        </div>
      ),
    },
  ];

  const activeProcessedStatus = selectedId
    ? processingStatusInfo?.processing_status || processingMap[selectedId] || "pending"
    : "pending";

  return (
    <div className={workspace.page}>
      <div className={workspace.pageHeader}>
        <div>
          <h1 className={workspace.heading}>Cloud Snapshots</h1>
          <p className={workspace.subheading}>
            Anonymized raw snapshots stored in Amazon S3 and processed analytics
            generated by AWS Lambda (no PII or exact coordinates).
          </p>
        </div>

        <button
          type="button"
          className={workspace.secondaryButton}
          onClick={() => loadStatusAndHistory()}
          disabled={isStatusLoading || isListLoading}
        >
          <RefreshIcon size={15} />
          <span>Refresh</span>
        </button>
      </div>

      {isStatusLoading && !cloudStatus ? (
        <LoadingState label="Checking AWS cloud integration status..." />
      ) : statusError ? (
        <ErrorState
          title="Unable to check cloud status"
          message={statusError}
          onRetry={() => loadStatusAndHistory()}
        />
      ) : (
        <>
          <div className={workspace.metricsGrid}>
            <MetricCard
              label="AWS Integration"
              value={isEnabled ? "Enabled" : "Disabled"}
              caption={
                cloudStatus?.region
                  ? `Region: ${cloudStatus.region}`
                  : "No region configured"
              }
              tag="Cloud Status"
            />
            <MetricCard
              label="Configuration"
              value={isConfigComplete ? "Complete" : "Incomplete"}
              caption={
                cloudStatus?.credentials_available === true
                  ? "Credentials available"
                  : cloudStatus?.credentials_available === false
                  ? "Credentials missing"
                  : "Check not performed"
              }
              tag="Cloud Status"
            />
            <MetricCard
              label="S3 Storage"
              value={isS3Configured ? "Configured" : "Not Configured"}
              caption={
                cloudStatus?.services?.s3?.checked
                  ? "Connectivity verified"
                  : "Unverified until live call"
              }
              tag="Amazon S3"
            />
            <MetricCard
              label="Listed Raw Snapshots"
              value={canUseS3 ? snapshots.length.toLocaleString() : "—"}
              caption={
                canUseS3
                  ? truncated
                    ? "More snapshots available"
                    : "Loaded from S3 metadata"
                  : "Requires AWS S3 configuration"
              }
              tag={canUseS3 ? "Amazon S3" : null}
            />
          </div>

          <section className={styles.statusCard} aria-label="AWS Integration Status">
            <div className={styles.statusTop}>
              <div>
                <div className={styles.statusTitleRow}>
                  <CloudIcon size={18} />
                  <h2 className={styles.statusTitle}>AWS Integration Status</h2>
                  <StatusBadge status={cloudStatus?.status || "disabled"} />
                </div>
                <p className={styles.statusMessage}>{cloudStatus?.message}</p>
              </div>
            </div>

            {!isEnabled ? (
              <div className={`${styles.banner} ${styles.bannerInfo}`} role="status">
                <InfoIcon size={16} />
                <div className={styles.bannerContent}>
                  <span className={styles.bannerTitle}>
                    Cloud snapshot storage requires AWS configuration
                  </span>
                  <span>
                    AWS integration is currently disabled (
                    <code>AWS_INTEGRATION_ENABLED=false</code>). Local operations
                    and core local operations continue to run without AWS
                    credentials. Set{" "}
                    <code>AWS_INTEGRATION_ENABLED=true</code>,{" "}
                    <code>AWS_REGION</code>, and <code>AWS_S3_BUCKET</code> in{" "}
                    <code>backend/.env</code> to enable S3 snapshot uploads.
                  </span>
                </div>
              </div>
            ) : !isConfigComplete || !isS3Configured ? (
              <div className={`${styles.banner} ${styles.bannerWarning}`} role="status">
                <AlertIcon size={16} />
                <div className={styles.bannerContent}>
                  <span className={styles.bannerTitle}>
                    S3 snapshot storage is not ready
                  </span>
                  <span>
                    {cloudStatus?.configuration_issues?.length
                      ? cloudStatus.configuration_issues.join(" ")
                      : "Configure AWS_S3_BUCKET in backend/.env before generating or listing cloud snapshots."}
                  </span>
                </div>
              </div>
            ) : null}

            <div className={styles.serviceGrid}>
              <div className={styles.serviceItem}>
                <div className={styles.serviceHeader}>
                  <span className={styles.serviceName}>Amazon S3</span>
                  <StatusBadge
                    status={cloudStatus?.services?.s3?.status || "disabled"}
                  />
                </div>
                <span className={styles.serviceNote}>
                  {cloudStatus?.services?.s3?.message}
                </span>
              </div>
              <div className={styles.serviceItem}>
                <div className={styles.serviceHeader}>
                  <span className={styles.serviceName}>Amazon SNS</span>
                  <StatusBadge
                    status={cloudStatus?.services?.sns?.status || "disabled"}
                  />
                </div>
                <span className={styles.serviceNote}>
                  {cloudStatus?.services?.sns?.message}
                </span>
              </div>
              <div className={styles.serviceItem}>
                <div className={styles.serviceHeader}>
                  <span className={styles.serviceName}>AWS Lambda</span>
                  <StatusBadge
                    status={cloudStatus?.services?.lambda?.status || "disabled"}
                  />
                </div>
                <span className={styles.serviceNote}>
                  {cloudStatus?.services?.lambda?.message}
                </span>
              </div>
            </div>
          </section>

          <section
            className={styles.statusCard}
            aria-label="Email Notifications Status"
          >
            <div className={styles.statusTop}>
              <div>
                <div className={styles.statusTitleRow}>
                  <BellIcon size={17} />
                  <h2 className={styles.statusTitle}>
                    Email Notifications (Amazon SNS)
                  </h2>
                  <StatusBadge
                    status={
                      notificationStatus?.notification_capability || "disabled"
                    }
                  />
                </div>
                <p className={styles.statusMessage}>
                  {notificationStatus?.message ||
                    "Notification status could not be retrieved from the backend."}
                </p>
              </div>
            </div>

            <div className={styles.serviceGrid}>
              <div className={styles.serviceItem}>
                <div className={styles.serviceHeader}>
                  <span className={styles.serviceName}>SNS Status</span>
                  <StatusBadge
                    status={
                      notificationStatus?.sns_enabled ? "approved" : "disabled"
                    }
                    labelOverride={
                      notificationStatus?.sns_enabled ? "Enabled" : "Disabled"
                    }
                  />
                </div>
                <span className={styles.serviceNote}>
                  Controlled by <code>AWS_SNS_ENABLED</code> (disabled by default).
                </span>
              </div>
              <div className={styles.serviceItem}>
                <div className={styles.serviceHeader}>
                  <span className={styles.serviceName}>Topic Configuration</span>
                  <StatusBadge
                    status={
                      notificationStatus?.topic_configured
                        ? notificationStatus?.topic_arn_valid
                          ? "configured_unverified"
                          : "misconfigured"
                        : "not_configured"
                    }
                    labelOverride={
                      notificationStatus?.topic_configured
                        ? notificationStatus?.topic_arn_valid
                          ? "Configured"
                          : "Invalid Format"
                        : "Not Configured"
                    }
                  />
                </div>
                <span className={styles.serviceNote}>
                  Full topic ARN is kept private on the backend.
                </span>
              </div>
              <div className={styles.serviceItem}>
                <div className={styles.serviceHeader}>
                  <span className={styles.serviceName}>Delivery Capability</span>
                  <StatusBadge
                    status={
                      notificationStatus?.notification_capability || "disabled"
                    }
                    labelOverride={
                      notificationStatus?.notification_capability ===
                      "configured_unverified"
                        ? "Configured (Unverified)"
                        : notificationStatus?.notification_capability ===
                          "misconfigured"
                        ? "Incomplete"
                        : "Inactive"
                    }
                  />
                </div>
                <span className={styles.serviceNote}>
                  Email subscriptions stay pending until confirmed by recipients.
                </span>
              </div>
            </div>

            {notificationStatus?.configuration_issues?.length ? (
              <div className={`${styles.banner} ${styles.bannerWarning}`} role="status">
                <AlertIcon size={16} />
                <div className={styles.bannerContent}>
                  <span className={styles.bannerTitle}>
                    SNS configuration requires attention
                  </span>
                  <span>
                    {notificationStatus.configuration_issues.join(" ")}
                  </span>
                </div>
              </div>
            ) : null}
          </section>

          <section className={styles.sectionCard} aria-label="Generate Cloud Snapshot">
            <div className={workspace.sectionHeader}>
              <div>
                <h2 className={workspace.sectionTitle}>
                  Generate Anonymized Raw Snapshot
                </h2>
                <p className={workspace.sectionSubtitle}>
                  Uploads to <code>snapshots/raw/YYYY/MM/DD/</code> without
                  requester names, descriptions, IDs, or exact coordinates.
                  Processed results appear under <code>snapshots/processed/</code>{" "}
                  after AWS Lambda executes.
                </p>
              </div>
            </div>

            <div className={styles.controlsRow}>
              <div className={filterStyles.wrapper}>
                <label htmlFor="snapshot-source" className={filterStyles.label}>
                  Data Source
                </label>
                <select
                  id="snapshot-source"
                  value={dataSource}
                  onChange={(event) => setDataSource(event.target.value)}
                  className={filterStyles.select}
                >
                  {SOURCE_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className={filterStyles.wrapper}>
                <label htmlFor="snapshot-history" className={filterStyles.label}>
                  History Window
                </label>
                <select
                  id="snapshot-history"
                  value={historyDays}
                  onChange={(event) => setHistoryDays(event.target.value)}
                  className={filterStyles.select}
                >
                  {HISTORY_OPTIONS.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className={styles.controlSpacer}>
                <button
                  type="button"
                  className={workspace.primaryButton}
                  onClick={handleGenerateSnapshot}
                  disabled={!canUseS3 || isUploading}
                >
                  <CloudIcon size={15} />
                  <span>
                    {isUploading
                      ? "Uploading to S3..."
                      : "Generate & Upload Snapshot"}
                  </span>
                </button>
              </div>
            </div>

            {dataSource === "demo" ? (
              <div className={`${styles.banner} ${styles.bannerWarning}`}>
                <InfoIcon size={16} />
                <div className={styles.bannerContent}>
                  <span>
                    <strong>Demonstration mode selected:</strong> Snapshot will be
                    explicitly tagged as <code>demonstration_dataset</code> and
                    will omit geographic aggregates so live MongoDB data is never
                    mixed in.
                  </span>
                </div>
              </div>
            ) : null}

            {uploadResult ? (
              <div className={`${styles.banner} ${styles.bannerSuccess}`} role="status">
                <InfoIcon size={16} />
                <div className={styles.bannerContent}>
                  <span className={styles.bannerTitle}>
                    Raw snapshot uploaded to S3 (processing pending)
                  </span>
                  <span>
                    ID: <span className={styles.mono}>{uploadResult.snapshot_id}</span>{" "}
                    · Source:{" "}
                    <strong>{formatSourceLabel(uploadResult.data_source)}</strong>{" "}
                    · Size: {formatBytes(uploadResult.size_bytes)} · Uploaded:{" "}
                    {formatDateTime(uploadResult.uploaded_at)}
                  </span>
                  <span className={styles.mono}>{uploadResult.object_key}</span>
                  <span>
                    Raw upload success does not mean Lambda processing has
                    finished. Check processing status to verify whether a
                    processed result exists.
                  </span>
                  <div className={styles.actionGroup} style={{ justifyContent: "flex-start", marginTop: 4 }}>
                    <button
                      type="button"
                      className={styles.linkButton}
                      onClick={() =>
                        handleOpenDetails(uploadResult.snapshot_id, "processed")
                      }
                    >
                      Check Processing & Inspect
                    </button>
                  </div>
                </div>
              </div>
            ) : null}

            {uploadError ? (
              <div className={`${styles.banner} ${styles.bannerError}`} role="alert">
                <AlertIcon size={16} />
                <div className={styles.bannerContent}>
                  <span className={styles.bannerTitle}>Snapshot upload failed</span>
                  <span>{uploadError}</span>
                </div>
              </div>
            ) : null}
          </section>

          <section className={styles.sectionCard} aria-label="Recent Cloud Snapshots">
            <div className={workspace.sectionHeader}>
              <div>
                <h2 className={workspace.sectionTitle}>Recent Raw Snapshots</h2>
                <p className={workspace.sectionSubtitle}>
                  Listed from S3 metadata under{" "}
                  <code>snapshots/raw/YYYY/MM/DD/</code> without downloading
                  every object. Use <strong>Check Status</strong> or{" "}
                  <strong>View</strong> to inspect Lambda processing state under{" "}
                  <code>snapshots/processed/</code>.
                </p>
              </div>
              {canUseS3 ? (
                <button
                  type="button"
                  className={workspace.secondaryButton}
                  onClick={() => loadSnapshotList()}
                  disabled={isListLoading}
                >
                  <RefreshIcon size={14} />
                  <span>Reload List</span>
                </button>
              ) : null}
            </div>

            {!canUseS3 ? (
              <EmptyState
                title="Cloud snapshot history unavailable"
                description="Enable AWS integration and configure AWS_S3_BUCKET in backend/.env to list or retrieve stored snapshots."
              />
            ) : isListLoading && snapshots.length === 0 ? (
              <LoadingState label="Loading snapshot metadata from S3..." />
            ) : listError ? (
              <ErrorState
                title="Failed to list S3 snapshots"
                message={listError}
                onRetry={() => loadSnapshotList()}
              />
            ) : snapshots.length === 0 ? (
              <EmptyState
                title="No cloud snapshots found"
                description="Generate and upload an anonymized raw snapshot above to store it in S3."
              />
            ) : (
              <>
                <DataTable
                  columns={columns}
                  rows={snapshots}
                  rowKey="snapshot_id"
                />
                <div className={styles.paginationRow}>
                  <span>Showing {snapshots.length} raw snapshot(s)</span>
                  {truncated && nextToken ? (
                    <button
                      type="button"
                      className={workspace.secondaryButton}
                      onClick={() =>
                        loadSnapshotList({ token: nextToken, append: true })
                      }
                      disabled={isListLoading}
                    >
                      {isListLoading ? "Loading..." : "Load More"}
                    </button>
                  ) : null}
                </div>
              </>
            )}
          </section>
        </>
      )}

      <Modal
        isOpen={Boolean(selectedId)}
        onClose={handleCloseDetails}
        title="Snapshot Details"
        description={selectedId || ""}
        footer={
          <button
            type="button"
            className={workspace.secondaryButton}
            onClick={handleCloseDetails}
          >
            Close
          </button>
        }
      >
        <div className={styles.detailStack}>
          <div className={styles.tabRow}>
            <div className={styles.tabButtons} role="tablist" aria-label="Snapshot view">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "raw"}
                className={`${styles.tabButton} ${
                  activeTab === "raw" ? styles.tabButtonActive : ""
                }`}
                onClick={() => setActiveTab("raw")}
              >
                Raw Snapshot
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "processed"}
                className={`${styles.tabButton} ${
                  activeTab === "processed" ? styles.tabButtonActive : ""
                }`}
                onClick={() => setActiveTab("processed")}
              >
                Processed Analytics
              </button>
            </div>

            <button
              type="button"
              className={styles.linkButton}
              onClick={() =>
                selectedId &&
                checkProcessingStatus(selectedId, { loadProcessed: true })
              }
              disabled={isProcessedLoading}
            >
              {isProcessedLoading ? "Checking..." : "Refresh Processing Status"}
            </button>
          </div>

          {activeTab === "raw" ? (
            isDetailLoading ? (
              <LoadingState label="Retrieving raw snapshot from S3..." />
            ) : detailError ? (
              <ErrorState
                title="Unable to retrieve raw snapshot"
                message={detailError}
                onRetry={() => handleOpenDetails(selectedId, "raw")}
              />
            ) : detailData ? (
              <div className={styles.detailStack}>
                <div className={styles.detailGrid}>
                  <div className={styles.detailField}>
                    <span className={styles.detailLabel}>Snapshot ID</span>
                    <span className={`${styles.detailValue} ${styles.mono}`}>
                      {detailData.snapshot_id}
                    </span>
                  </div>
                  <div className={styles.detailField}>
                    <span className={styles.detailLabel}>Artifact Type</span>
                    <span className={styles.detailValue}>
                      Raw snapshot (<code>snapshots/raw/</code>)
                    </span>
                  </div>
                  <div className={styles.detailField}>
                    <span className={styles.detailLabel}>Data Source</span>
                    <span className={styles.detailValue}>
                      <span
                        className={`${styles.sourcePill} ${
                          detailData.is_demonstration_data
                            ? styles.sourceDemo
                            : styles.sourceLive
                        }`}
                      >
                        {detailData.is_demonstration_data
                          ? "Demonstration Dataset"
                          : "Live Database"}
                      </span>
                    </span>
                  </div>
                  <div className={styles.detailField}>
                    <span className={styles.detailLabel}>Created (UTC)</span>
                    <span className={styles.detailValue}>
                      {formatDateTime(detailData.created_at)}
                    </span>
                  </div>
                  <div className={styles.detailField}>
                    <span className={styles.detailLabel}>Date Range</span>
                    <span className={styles.detailValue}>
                      {formatDate(detailData.date_range?.start_date)} –{" "}
                      {formatDate(detailData.date_range?.end_date)}
                    </span>
                  </div>
                  <div className={styles.detailField}>
                    <span className={styles.detailLabel}>Total Requests</span>
                    <span className={styles.detailValue}>
                      {detailData.total_request_count?.toLocaleString()}
                    </span>
                  </div>
                </div>

                {detailData.priority_counts ? (
                  <div>
                    <div className={styles.detailSectionTitle}>Priority Counts</div>
                    <div className={styles.priorityRow}>
                      {["critical", "high", "medium", "low"].map((tier) => (
                        <div key={tier} className={styles.priorityBox}>
                          <span className={styles.detailLabel}>{tier}</span>
                          <span className={styles.priorityCount}>
                            {(detailData.priority_counts[tier] ?? 0).toLocaleString()}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}

                <div>
                  <div className={styles.detailSectionTitle}>
                    Aggregated Demand by Category
                  </div>
                  <DataTable
                    rowKey="category"
                    rows={detailData.demand_by_category || []}
                    columns={[
                      {
                        key: "category",
                        header: "Category",
                        render: (r) => formatCategory(r.category),
                      },
                      {
                        key: "total_demand",
                        header: "Demand",
                        align: "right",
                        render: (r) => r.total_demand.toLocaleString(),
                      },
                      {
                        key: "request_count",
                        header: "Requests",
                        align: "right",
                        render: (r) => r.request_count.toLocaleString(),
                      },
                      {
                        key: "daily_average",
                        header: "Daily Avg",
                        align: "right",
                        render: (r) => r.daily_average.toFixed(1),
                      },
                    ]}
                  />
                </div>

                {detailData.unavailable_sections?.length ? (
                  <div className={`${styles.banner} ${styles.bannerInfo}`}>
                    <InfoIcon size={16} />
                    <div className={styles.bannerContent}>
                      <span>
                        Explicitly unavailable sections:{" "}
                        {detailData.unavailable_sections.join(", ")}.
                      </span>
                    </div>
                  </div>
                ) : null}

                {detailData.geographic_aggregates?.length ? (
                  <div>
                    <div className={styles.detailSectionTitle}>
                      Regional Aggregates (No Exact Coordinates)
                    </div>
                    <DataTable
                      rowKey="location_key"
                      rows={detailData.geographic_aggregates}
                      columns={[
                        { key: "display_name", header: "Location" },
                        { key: "request_count", header: "Requests", align: "right" },
                        { key: "total_demand", header: "Demand", align: "right" },
                        {
                          key: "hotspot_score",
                          header: "Hotspot Score",
                          align: "right",
                          render: (r) => `${r.hotspot_score.toFixed(1)}/100`,
                        },
                      ]}
                    />
                  </div>
                ) : null}
              </div>
            ) : null
          ) : isProcessedLoading ? (
            <LoadingState label="Checking processed analytics in S3..." />
          ) : processedError ? (
            <ErrorState
              title="Unable to check processed analytics"
              message={processedError}
              onRetry={() =>
                selectedId &&
                checkProcessingStatus(selectedId, { loadProcessed: true })
              }
            />
          ) : (
            <div className={styles.detailStack}>
              <div className={styles.detailGrid}>
                <div className={styles.detailField}>
                  <span className={styles.detailLabel}>Processing Status</span>
                  <span className={styles.detailValue}>
                    <StatusBadge status={activeProcessedStatus} />
                  </span>
                </div>
                <div className={styles.detailField}>
                  <span className={styles.detailLabel}>Artifact Type</span>
                  <span className={styles.detailValue}>
                    Processed result (<code>snapshots/processed/</code>)
                  </span>
                </div>
                {processingStatusInfo?.processed_object_key ? (
                  <div className={styles.detailField}>
                    <span className={styles.detailLabel}>Processed Object Key</span>
                    <span className={`${styles.detailValue} ${styles.mono}`}>
                      {processingStatusInfo.processed_object_key}
                    </span>
                  </div>
                ) : null}
                {processingStatusInfo?.processed_at ? (
                  <div className={styles.detailField}>
                    <span className={styles.detailLabel}>Processed At (UTC)</span>
                    <span className={styles.detailValue}>
                      {formatDateTime(processingStatusInfo.processed_at)}
                    </span>
                  </div>
                ) : null}
              </div>

              {!processedData ? (
                <div
                  className={`${styles.banner} ${
                    activeProcessedStatus === "failed"
                      ? styles.bannerError
                      : styles.bannerWarning
                  }`}
                  role="status"
                >
                  <InfoIcon size={16} />
                  <div className={styles.bannerContent}>
                    <span className={styles.bannerTitle}>
                      {activeProcessedStatus === "failed"
                        ? "Processed analytics failed or invalid"
                        : "Processed analytics not available yet"}
                    </span>
                    <span>
                      {processingStatusInfo?.message ||
                        "No processed analytics object exists under snapshots/processed/ for this snapshot yet."}
                    </span>
                  </div>
                </div>
              ) : (
                <>
                  <div className={styles.detailGrid}>
                    <div className={styles.detailField}>
                      <span className={styles.detailLabel}>Data Source</span>
                      <span className={styles.detailValue}>
                        <span
                          className={`${styles.sourcePill} ${
                            processedData.is_demonstration_data
                              ? styles.sourceDemo
                              : styles.sourceLive
                          }`}
                        >
                          {processedData.is_demonstration_data
                            ? "Demonstration Dataset"
                            : "Live Database"}
                        </span>
                      </span>
                    </div>
                    <div className={styles.detailField}>
                      <span className={styles.detailLabel}>Totals</span>
                      <span className={styles.detailValue}>
                        {processedData.analytics.total_requests.toLocaleString()}{" "}
                        requests ·{" "}
                        {processedData.analytics.total_demand.toLocaleString()}{" "}
                        demand units
                      </span>
                    </div>
                    <div className={styles.detailField}>
                      <span className={styles.detailLabel}>Daily Summary</span>
                      <span className={styles.detailValue}>
                        {processedData.analytics.daily_demand_summary.active_days_count}{" "}
                        active /{" "}
                        {processedData.analytics.daily_demand_summary.days_count}{" "}
                        days · Avg{" "}
                        {processedData.analytics.daily_demand_summary.average_daily_quantity ??
                          "—"}
                      </span>
                    </div>
                    <div className={styles.detailField}>
                      <span className={styles.detailLabel}>Geographic Data</span>
                      <span className={styles.detailValue}>
                        {processedData.analytics.geographic_availability.available
                          ? `${
                              processedData.analytics.geographic_availability
                                .locations_count ?? "—"
                            } locations · ${
                              processedData.analytics.geographic_availability
                                .hotspots_count ?? "—"
                            } hotspots`
                          : "Unavailable (not treated as zero)"}
                      </span>
                    </div>
                  </div>

                  {!processedData.analytics.geographic_availability.available ? (
                    <div className={`${styles.banner} ${styles.bannerInfo}`}>
                      <InfoIcon size={16} />
                      <div className={styles.bannerContent}>
                        <span>
                          {processedData.analytics.geographic_availability.reason ||
                            "Geographic section is unavailable for this snapshot."}
                        </span>
                      </div>
                    </div>
                  ) : null}

                  <div>
                    <div className={styles.detailSectionTitle}>
                      Processed Demand by Category
                    </div>
                    <DataTable
                      rowKey="category"
                      rows={processedData.analytics.demand_by_category || []}
                      columns={[
                        {
                          key: "category",
                          header: "Category",
                          render: (r) => formatCategory(r.category),
                        },
                        {
                          key: "total_demand",
                          header: "Demand",
                          align: "right",
                          render: (r) => r.total_demand.toLocaleString(),
                        },
                        {
                          key: "share_of_total_demand_pct",
                          header: "Share",
                          align: "right",
                          render: (r) =>
                            r.share_of_total_demand_pct !== null &&
                            r.share_of_total_demand_pct !== undefined
                              ? `${r.share_of_total_demand_pct.toFixed(2)}%`
                              : "—",
                        },
                      ]}
                    />
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
