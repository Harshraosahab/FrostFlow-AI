import { Link } from "react-router-dom";
import frostFlowMark from "../assets/frostflow-mark.svg";
import { StatusBadge } from "../components/StatusBadge";
import styles from "./AppShell.module.css";

export function AppShell({ status, children }) {
  return (
    <div className={styles.shell}>
      <header className={styles.header}>
        <div className={styles.headerInner}>
          <Link to="/" className={styles.brand}>
            <img
              src={frostFlowMark}
              alt=""
              width={24}
              height={24}
              className={styles.logo}
            />
            <span className={styles.brandName}>FrostFlow AI</span>
            <span className={styles.phaseTag}>Phase 1</span>
          </Link>

          <div className={styles.headerActions}>
            <StatusBadge status={status} />
          </div>
        </div>
      </header>

      <main className={styles.main}>
        <div className={styles.container}>{children}</div>
      </main>

      <footer className={styles.footer}>
        <div className={styles.footerInner}>
          <span>FrostFlow AI · Winter Relief Operations Platform</span>
          <span>Foundation Build (Part 1)</span>
        </div>
      </footer>
    </div>
  );
}
