import { useEffect } from "react";
import { NavLink } from "react-router-dom";
import frostFlowMark from "../assets/frostflow-mark.svg";
import {
  AllocationIcon,
  AnalyticsIcon,
  CloseIcon,
  CloudIcon,
  InventoryIcon,
  MapPinIcon,
  OverviewIcon,
  RequestsIcon,
  UserIcon,
} from "./Icons";
import styles from "./Sidebar.module.css";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: OverviewIcon, end: true },
  { to: "/requests", label: "Relief Requests", icon: RequestsIcon },
  { to: "/inventory", label: "Inventory", icon: InventoryIcon },
  { to: "/allocation", label: "Resource Allocation", icon: AllocationIcon },
  { to: "/analytics", label: "Demand Analytics", icon: AnalyticsIcon },
  { to: "/geo", label: "Geographic Intelligence", icon: MapPinIcon },
  { to: "/cloud", label: "Cloud Snapshots", icon: CloudIcon },
];

export function Sidebar({ isMobileOpen, onCloseMobile }) {
  useEffect(() => {
    if (!isMobileOpen) {
      return undefined;
    }

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        onCloseMobile();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isMobileOpen, onCloseMobile]);

  return (
    <>
      {isMobileOpen ? (
        <div
          className={styles.mobileBackdrop}
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      ) : null}

      <aside
        className={`${styles.sidebar} ${
          isMobileOpen ? styles.sidebarOpen : ""
        }`}
        aria-label="Primary navigation"
      >
        <div className={styles.brandHeader}>
          <div className={styles.brandGroup}>
            <img
              src={frostFlowMark}
              alt=""
              width={26}
              height={26}
              className={styles.brandLogo}
            />
            <div>
              <div className={styles.brandName}>FrostFlow AI</div>
              <div className={styles.brandSub}>Relief Operations</div>
            </div>
          </div>

          <button
            type="button"
            onClick={onCloseMobile}
            className={styles.mobileClose}
            aria-label="Close navigation menu"
          >
            <CloseIcon size={16} />
          </button>
        </div>

        <nav className={styles.nav} aria-label="Sidebar sections">
          <div className={styles.navSectionLabel}>Operations</div>
          <ul className={styles.navList}>
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.to}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    onClick={onCloseMobile}
                    className={({ isActive }) =>
                      `${styles.navLink} ${isActive ? styles.navLinkActive : ""}`
                    }
                  >
                    <Icon size={16} className={styles.navIcon} />
                    <span>{item.label}</span>
                  </NavLink>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className={styles.profileFooter}>
          <div className={styles.profileAvatar} aria-hidden="true">
            <UserIcon size={15} />
          </div>
          <div className={styles.profileInfo}>
            <div className={styles.profileName}>Relief Coordinator</div>
            <div className={styles.profileRole}>NGO Operations Console</div>
          </div>
        </div>
      </aside>
    </>
  );
}
