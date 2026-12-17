import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useDemoOperations } from "../context/DemoOperationsContext";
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
  const { requests, inventory, notifications, markAllNotificationsRead } =
    useDemoOperations();

  const [searchTerm, setSearchTerm] = useState("");
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [activePopover, setActivePopover] = useState(null);
  const topbarRef = useRef(null);

  const unreadCount = useMemo(
    () => notifications.filter((item) => !item.read).length,
    [notifications]
  );

  const searchResults = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) {
      return [];
    }

    const requestMatches = requests
      .filter(
        (req) =>
          req.id.toLowerCase().includes(q) ||
          req.location.toLowerCase().includes(q) ||
          req.category.toLowerCase().includes(q)
      )
      .slice(0, 3)
      .map((req) => ({
        id: req.id,
        title: `${req.id} · ${req.location}`,
        meta: `${req.category} (${req.priority})`,
        to: `/requests?q=${encodeURIComponent(req.id)}`,
      }));

    const inventoryMatches = inventory
      .filter(
        (item) =>
          item.supplyName.toLowerCase().includes(q) ||
          item.category.toLowerCase().includes(q) ||
          item.warehouse.toLowerCase().includes(q)
      )
      .slice(0, 2)
      .map((item) => ({
        id: item.id,
        title: item.supplyName,
        meta: `Inventory · ${item.availableQuantity} ${item.unit}`,
        to: `/inventory?q=${encodeURIComponent(item.supplyName)}`,
      }));

    return [...requestMatches, ...inventoryMatches];
  }, [searchTerm, requests, inventory]);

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
    if (!searchTerm.trim()) {
      return;
    }
    if (searchResults.length > 0) {
      navigate(searchResults[0].to);
    } else {
      navigate(`/requests?q=${encodeURIComponent(searchTerm.trim())}`);
    }
    setIsSearchOpen(false);
  };

  const togglePopover = (name) => {
    setIsSearchOpen(false);
    setActivePopover((current) => (current === name ? null : name));
  };

  const isChecking = backendHealth.status === CONNECTION_STATES.CHECKING;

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
            placeholder="Search demo requests or supplies..."
            aria-label="Search demo requests or supplies"
            className={styles.searchInput}
          />
          {isSearchOpen && searchTerm.trim() ? (
            <div className={styles.searchDropdown} role="listbox">
              {searchResults.length > 0 ? (
                searchResults.map((result) => (
                  <button
                    key={result.id}
                    type="button"
                    className={styles.searchResultItem}
                    onClick={() => {
                      navigate(result.to);
                      setIsSearchOpen(false);
                    }}
                  >
                    <span className={styles.resultTitle}>{result.title}</span>
                    <span className={styles.resultMeta}>{result.meta}</span>
                  </button>
                ))
              ) : (
                <div className={styles.searchEmpty}>
                  No sample matches. Press Enter to filter Relief Requests.
                </div>
              )}
            </div>
          ) : null}
        </form>

        <div className={styles.healthControl}>
          <StatusBadge status={backendHealth.status} />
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
                  Alerts (Sample Data)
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
            <span className={styles.profileLabel}>Demo Ops</span>
            <ChevronDownIcon size={13} />
          </button>

          {activePopover === "profile" ? (
            <div
              className={styles.popover}
              role="dialog"
              aria-label="Operator profile menu"
            >
              <div className={styles.profileMenuHeader}>
                <div className={styles.profileMenuName}>Demo Coordinator</div>
                <div className={styles.profileMenuEmail}>
                  coordinator@frostflow.demo
                </div>
                <div className={styles.profileMenuMeta}>
                  Phase 2 UI Preview · Backend Health:{" "}
                  <strong>
                    {backendHealth.status === CONNECTION_STATES.CONNECTED
                      ? "Connected"
                      : backendHealth.status === CONNECTION_STATES.CHECKING
                      ? "Checking"
                      : "Disconnected"}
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
