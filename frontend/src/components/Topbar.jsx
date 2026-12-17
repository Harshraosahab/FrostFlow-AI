import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { INITIAL_DEMO_NOTIFICATIONS } from "../data/demoData";
import { CONNECTION_STATES } from "../hooks/useBackendHealth";
import {
  BellIcon,
  ChevronDownIcon,
  MenuIcon,
  RefreshIcon,
  SearchIcon,
  UserIcon,
} from "./Icons";
import { StatusBadge } from "./StatusBadge";
import styles from "./Topbar.module.css";

export function Topbar({
  pageTitle,
  breadcrumb,
  backendHealth,
  onOpenMobileNav,
}) {
  const navigate = useNavigate();

  const [searchTerm, setSearchTerm] = useState("");
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [activePopover, setActivePopover] = useState(null);
  const [notifications, setNotifications] = useState(INITIAL_DEMO_NOTIFICATIONS);
  const topbarRef = useRef(null);

  const unreadCount = useMemo(
    () => notifications.filter((item) => !item.read).length,
    [notifications]
  );

  useEffect(() => {
    const handlePointerDown = (event) => {
      if (topbarRef.current && !topbarRef.current.contains(event.target)) {
        setActivePopover(null);
        setIsSearchOpen(false);
      }
    };

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        setActivePopover(null);
        setIsSearchOpen(false);
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const handleSearchSubmit = (event) => {
    event.preventDefault();
    const query = searchTerm.trim();
    if (!query) {
      return;
    }
    navigate(`/requests?q=${encodeURIComponent(query)}`);
    setIsSearchOpen(false);
  };

  const togglePopover = (name) => {
    setIsSearchOpen(false);
    setActivePopover((current) => (current === name ? null : name));
  };

  const markAllNotificationsRead = () => {
    setNotifications((prev) => prev.map((item) => ({ ...item, read: true })));
  };

  const isChecking = backendHealth.status === CONNECTION_STATES.CHECKING;
  const badgeStatus =
    backendHealth.status === CONNECTION_STATES.CONNECTED &&
    backendHealth.healthData?.database === "disconnected"
      ? "degraded"
      : backendHealth.status;

  return (
    <header className={styles.topbar} ref={topbarRef}>
      <div className={styles.leftGroup}>
        <button
          type="button"
          onClick={onOpenMobileNav}
          className={styles.menuButton}
          aria-label="Open navigation menu"
        >
          <MenuIcon size={18} />
        </button>

        <div className={styles.titleBlock}>
          <div className={styles.breadcrumb} aria-label="Breadcrumb">
            <span>FrostFlow AI</span>
            <span aria-hidden="true">/</span>
            <span>{breadcrumb || pageTitle}</span>
          </div>
          <h1 className={styles.pageTitle}>{pageTitle}</h1>
        </div>
      </div>

      <div className={styles.rightGroup}>
        <form
          className={styles.searchForm}
          onSubmit={handleSearchSubmit}
          role="search"
        >
          <SearchIcon size={14} className={styles.searchIcon} />
          <input
            type="search"
            value={searchTerm}
            onFocus={() => setIsSearchOpen(true)}
            onChange={(event) => {
              setSearchTerm(event.target.value);
              setIsSearchOpen(true);
            }}
            placeholder="Search requests or inventory..."
            aria-label="Search requests or inventory"
            className={styles.searchInput}
          />
          {isSearchOpen && searchTerm.trim() ? (
            <div className={styles.searchDropdown} role="listbox">
              <button
                type="button"
                className={styles.searchResultItem}
                onClick={() => {
                  navigate(`/requests?q=${encodeURIComponent(searchTerm.trim())}`);
                  setIsSearchOpen(false);
                }}
              >
                <span className={styles.resultTitle}>
                  Search Relief Requests
                </span>
                <span className={styles.resultMeta}>
                  Filter requests for "{searchTerm.trim()}"
                </span>
              </button>
              <button
                type="button"
                className={styles.searchResultItem}
                onClick={() => {
                  navigate(`/inventory?q=${encodeURIComponent(searchTerm.trim())}`);
                  setIsSearchOpen(false);
                }}
              >
                <span className={styles.resultTitle}>Search Inventory</span>
                <span className={styles.resultMeta}>
                  Filter inventory for "{searchTerm.trim()}"
                </span>
              </button>
            </div>
          ) : null}
        </form>

        <div className={styles.healthControl}>
          <StatusBadge status={badgeStatus} />
          <button
            type="button"
            onClick={backendHealth.checkHealth}
            disabled={isChecking}
            className={styles.iconButton}
            aria-label="Recheck backend health"
            title={`Backend API (${backendHealth.apiBaseUrl}/api/health)`}
          >
            <RefreshIcon
              size={14}
              className={isChecking ? styles.spinning : ""}
            />
          </button>
        </div>

        <div className={styles.popoverAnchor}>
          <button
            type="button"
            onClick={() => togglePopover("notifications")}
            className={styles.iconButton}
            aria-label="Toggle sample notifications"
            aria-expanded={activePopover === "notifications"}
          >
            <BellIcon size={16} />
            {unreadCount > 0 ? (
              <span className={styles.unreadCount}>{unreadCount}</span>
            ) : null}
          </button>

          {activePopover === "notifications" ? (
            <div
              className={styles.popover}
              role="dialog"
              aria-label="Sample Notifications"
            >
              <div className={styles.popoverHeader}>
                <span className={styles.popoverTitle}>
                  Alerts (Sample Preview)
                </span>
                {unreadCount > 0 ? (
                  <button
                    type="button"
                    onClick={markAllNotificationsRead}
                    className={styles.textAction}
                  >
                    Mark all read
                  </button>
                ) : null}
              </div>
              <ul className={styles.notificationList}>
                {notifications.map((item) => (
                  <li
                    key={item.id}
                    className={`${styles.notificationItem} ${
                      item.read ? styles.notificationRead : ""
                    }`}
                  >
                    <div className={styles.notificationTitle}>{item.title}</div>
                    <div className={styles.notificationDetail}>
                      {item.detail}
                    </div>
                    <div className={styles.notificationTime}>{item.time}</div>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>

        <div className={styles.popoverAnchor}>
          <button
            type="button"
            onClick={() => togglePopover("profile")}
            className={styles.profileButton}
            aria-expanded={activePopover === "profile"}
          >
            <span className={styles.profileIcon} aria-hidden="true">
              <UserIcon size={14} />
            </span>
            <span className={styles.profileLabel}>Coordinator</span>
            <ChevronDownIcon size={13} />
          </button>

          {activePopover === "profile" ? (
            <div
              className={styles.popover}
              role="dialog"
              aria-label="Operator profile menu"
            >
              <div className={styles.profileMenuHeader}>
                <div className={styles.profileMenuName}>Operations Console</div>
                <div className={styles.profileMenuEmail}>
                  Part 3 · MongoDB Connected UI
                </div>
                <div className={styles.profileMenuMeta}>
                  API:{" "}
                  <strong>
                    {backendHealth.status === CONNECTION_STATES.CONNECTED
                      ? "Online"
                      : backendHealth.status === CONNECTION_STATES.CHECKING
                      ? "Checking"
                      : "Offline"}
                  </strong>{" "}
                  · DB:{" "}
                  <strong>
                    {backendHealth.healthData?.database || "unknown"}
                  </strong>
                </div>
              </div>
              <div className={styles.profileMenuLinks}>
                <button
                  type="button"
                  className={styles.menuLink}
                  onClick={() => {
                    navigate("/");
                    setActivePopover(null);
                  }}
                >
                  Overview Dashboard
                </button>
                <button
                  type="button"
                  className={styles.menuLink}
                  onClick={() => {
                    navigate("/requests");
                    setActivePopover(null);
                  }}
                >
                  Relief Requests
                </button>
                <button
                  type="button"
                  className={styles.menuLink}
                  onClick={() => {
                    navigate("/inventory");
                    setActivePopover(null);
                  }}
                >
                  Inventory Workspace
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
