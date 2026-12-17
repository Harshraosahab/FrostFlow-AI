import { useState } from "react";
import { Sidebar } from "../components/Sidebar";
import { Topbar } from "../components/Topbar";
import styles from "./DashboardLayout.module.css";

export function DashboardLayout({
  pageTitle,
  breadcrumb,
  backendHealth,
  children,
}) {
  const [isMobileNavOpen, setIsMobileNavOpen] = useState(false);

  return (
    <div className={styles.layout}>
      <Sidebar
        isMobileOpen={isMobileNavOpen}
        onCloseMobile={() => setIsMobileNavOpen(false)}
      />

      <div className={styles.workspace}>
        <Topbar
          pageTitle={pageTitle}
          breadcrumb={breadcrumb}
          backendHealth={backendHealth}
          onOpenMobileNav={() => setIsMobileNavOpen(true)}
        />

        <main className={styles.main}>
          <div className={styles.container}>{children}</div>
        </main>

        <footer className={styles.footer}>
          <span>FrostFlow AI · Winter Relief Operations Console</span>
          <span>Part 3 · FastAPI &amp; MongoDB</span>
        </footer>
      </div>
    </div>
  );
}
