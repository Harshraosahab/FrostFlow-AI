import { BrowserRouter, Route, Routes, useLocation } from "react-router-dom";
import { useBackendHealth } from "./hooks/useBackendHealth";
import { DashboardLayout } from "./layouts/DashboardLayout";
import { CloudSnapshotsPage } from "./pages/CloudSnapshotsPage";
import { DemandAnalyticsPage } from "./pages/DemandAnalyticsPage";
import { GeographicIntelligencePage } from "./pages/GeographicIntelligencePage";
import { InventoryPage } from "./pages/InventoryPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { OverviewPage } from "./pages/OverviewPage";
import { ReliefRequestsPage } from "./pages/ReliefRequestsPage";
import { ResourceAllocationPage } from "./pages/ResourceAllocationPage";

const ROUTE_META = {
  "/": { title: "Overview", breadcrumb: "Overview" },
  "/requests": { title: "Relief Requests", breadcrumb: "Relief Requests" },
  "/inventory": { title: "Inventory", breadcrumb: "Inventory" },
  "/allocation": {
    title: "Resource Allocation",
    breadcrumb: "Resource Allocation",
  },
  "/analytics": { title: "Demand Analytics", breadcrumb: "Demand Analytics" },
  "/geo": {
    title: "Geographic Intelligence",
    breadcrumb: "Geographic Intelligence",
  },
  "/cloud": { title: "Cloud Snapshots", breadcrumb: "Cloud Snapshots" },
};

function AppRoutes() {
  const location = useLocation();
  const backendHealth = useBackendHealth();
  const meta = ROUTE_META[location.pathname] || {
    title: "Page Not Found",
    breadcrumb: "404",
  };

  return (
    <DashboardLayout
      pageTitle={meta.title}
      breadcrumb={meta.breadcrumb}
      backendHealth={backendHealth}
    >
      <Routes>
        <Route
          path="/"
          element={<OverviewPage backendHealth={backendHealth} />}
        />
        <Route path="/requests" element={<ReliefRequestsPage />} />
        <Route path="/inventory" element={<InventoryPage />} />
        <Route path="/allocation" element={<ResourceAllocationPage />} />
        <Route path="/analytics" element={<DemandAnalyticsPage />} />
        <Route path="/geo" element={<GeographicIntelligencePage />} />
        <Route path="/cloud" element={<CloudSnapshotsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </DashboardLayout>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
