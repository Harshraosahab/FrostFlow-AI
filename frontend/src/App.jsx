import { BrowserRouter, Route, Routes } from "react-router-dom";
import { useBackendHealth } from "./hooks/useBackendHealth";
import { AppShell } from "./layouts/AppShell";
import { HomePage } from "./pages/HomePage";
import { NotFoundPage } from "./pages/NotFoundPage";

export default function App() {
  const backendHealth = useBackendHealth();

  return (
    <BrowserRouter>
      <AppShell status={backendHealth.status}>
        <Routes>
          <Route path="/" element={<HomePage backendHealth={backendHealth} />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </AppShell>
    </BrowserRouter>
  );
}
