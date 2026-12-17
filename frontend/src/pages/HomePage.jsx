import {
  AllocationIcon,
  ClassifyIcon,
  ConsoleIcon,
  ForecastIcon,
  IntakeIcon,
  InventoryIcon,
  MapPinIcon,
  RefreshIcon,
  ServerIcon,
} from "../components/Icons";
import { StatusBadge } from "../components/StatusBadge";
import { CONNECTION_STATES } from "../hooks/useBackendHealth";
import styles from "./HomePage.module.css";

const PLANNED_MODULES = [
  {
    id: "requests",
    title: "Relief Request Management",
    description:
      "Structured intake and lifecycle tracking for regional winter aid requests.",
    icon: IntakeIcon,
  },
  {
    id: "classification",
    title: "Emergency Request Classification",
    description:
      "Automated urgency triage and supply category tagging for incoming reports.",
    icon: ClassifyIcon,
  },
  {
    id: "forecasting",
    title: "Winter Demand Forecasting",
    description:
      "Time-series and weather-correlated projections for seasonal supply needs.",
    icon: ForecastIcon,
  },
  {
    id: "inventory",
    title: "Relief Inventory Management",
    description:
      "Warehouse stock visibility across blankets, heating fuel, shelter kits, and medical aid.",
    icon: InventoryIcon,
  },
  {
    id: "allocation",
    title: "Intelligent Resource Allocation",
    description:
      "Constraint-aware dispatch recommendations balancing severity, stock, and transit.",
    icon: AllocationIcon,
  },
  {
    id: "hotspots",
    title: "Demand Hotspot Visualization",
    description:
      "Geographic concentration mapping to identify underserved cold-weather zones.",
    icon: MapPinIcon,
  },
  {
    id: "console",
    title: "NGO Operations Dashboard",
    description:
      "Unified operational workspace for coordinators to review, approve, and monitor relief.",
    icon: ConsoleIcon,
  },
];

function formatTimestamp(date) {
  if (!date) {
    return "Not yet verified";
  }
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function HomePage({ backendHealth }) {
  const {
    status,
    healthData,
    errorMessage,
    lastCheckedAt,
    apiBaseUrl,
    checkHealth,
  } = backendHealth;

  const isChecking = status === CONNECTION_STATES.CHECKING;
  const isConnected = status === CONNECTION_STATES.CONNECTED;
  const isUnavailable = status === CONNECTION_STATES.UNAVAILABLE;

  return (
    <div className={styles.page}>
      <section className={styles.introSection} aria-labelledby="page-title">
        <p className={styles.eyebrow}>Platform Foundation · Part 1 of 10</p>
        <h1 id="page-title" className={styles.title}>
          Winter relief demand forecasting and intelligent resource allocation.
        </h1>
        <p className={styles.subtitle}>
          FrostFlow AI helps humanitarian teams coordinate winter aid across
          intake, demand forecasting, inventory tracking, and distribution. This
          initial release establishes the core frontend, FastAPI service layer,
          and environment configuration for upcoming phases.
        </p>
      </section>

      <section className={styles.panel} aria-labelledby="connectivity-heading">
        <div className={styles.panelHeader}>
          <div className={styles.panelTitleGroup}>
            <span className={styles.panelIcon}>
              <ServerIcon size={16} />
            </span>
            <div>
              <h2 id="connectivity-heading" className={styles.panelTitle}>
                Backend Connectivity
              </h2>
              <p className={styles.panelDescription}>
                Live health verification against the configured FastAPI service.
              </p>
            </div>
          </div>

          <div className={styles.panelActions}>
            <StatusBadge status={status} />
            <button
              type="button"
              onClick={checkHealth}
              disabled={isChecking}
              className={styles.retryButton}
            >
              <RefreshIcon
                size={14}
                className={isChecking ? styles.spinning : ""}
              />
              <span>{isChecking ? "Checking..." : "Check health"}</span>
            </button>
          </div>
        </div>

        <div className={styles.panelBody}>
          {isChecking && (
            <div className={styles.stateNotice} data-state="checking">
              <p className={styles.stateTitle}>Verifying backend connection</p>
              <p className={styles.stateText}>
                Sending request to <code>{apiBaseUrl}/api/health</code>.
              </p>
            </div>
          )}

          {isConnected && healthData && (
            <div className={styles.stateNotice} data-state="connected">
              <p className={styles.stateTitle}>
                Connected to {healthData.application}
              </p>
              <p className={styles.stateText}>
                The FastAPI backend responded with status{" "}
                <code>{healthData.status}</code>. Frontend and backend
                communication is operational.
              </p>
            </div>
          )}

          {isUnavailable && (
            <div className={styles.stateNotice} data-state="unavailable">
              <p className={styles.stateTitle}>Backend service unavailable</p>
              <p className={styles.stateText}>{errorMessage}</p>
            </div>
          )}

          <dl className={styles.metaGrid}>
            <div className={styles.metaItem}>
              <dt className={styles.metaLabel}>Configured API Base URL</dt>
              <dd className={styles.metaValue}>
                <code>{apiBaseUrl}</code>
              </dd>
            </div>
            <div className={styles.metaItem}>
              <dt className={styles.metaLabel}>Health Endpoint</dt>
              <dd className={styles.metaValue}>
                <code>GET /api/health</code>
              </dd>
            </div>
            <div className={styles.metaItem}>
              <dt className={styles.metaLabel}>Reported Application</dt>
              <dd className={styles.metaValue}>
                {healthData?.application || "Unavailable"}
              </dd>
            </div>
            <div className={styles.metaItem}>
              <dt className={styles.metaLabel}>Last Checked</dt>
              <dd className={styles.metaValue}>
                {formatTimestamp(lastCheckedAt)}
              </dd>
            </div>
          </dl>
        </div>
      </section>

      <section className={styles.roadmapSection} aria-labelledby="roadmap-heading">
        <div className={styles.sectionHeader}>
          <h2 id="roadmap-heading" className={styles.sectionTitle}>
            Planned System Modules
          </h2>
          <p className={styles.sectionDescription}>
            Scheduled capabilities to be implemented across Parts 2 through 10.
          </p>
        </div>

        <div className={styles.moduleGrid}>
          {PLANNED_MODULES.map((module) => {
            const IconComponent = module.icon;
            return (
              <article key={module.id} className={styles.moduleCard}>
                <div className={styles.moduleTop}>
                  <span className={styles.moduleIcon}>
                    <IconComponent size={16} />
                  </span>
                  <span className={styles.plannedTag}>Planned</span>
                </div>
                <h3 className={styles.moduleTitle}>{module.title}</h3>
                <p className={styles.moduleDescription}>
                  {module.description}
                </p>
              </article>
            );
          })}
        </div>
      </section>
    </div>
  );
}
