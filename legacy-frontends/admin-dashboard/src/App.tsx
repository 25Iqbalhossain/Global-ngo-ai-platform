import { Navigate, Route, Routes } from "react-router-dom";

import PageShell from "./components/PageShell";
import { useAuth } from "./hooks/useAuth";

import LoginPage from "./pages/LoginPage";
import UploadPage from "./pages/UploadPage";
import DashboardPage from "./pages/DashboardPage";
import OperationsPage from "./pages/OperationsPage";

function App() {
  const { isAuthenticated } = useAuth();

  return (
    <PageShell>
      <Routes>
        <Route path="/" element={<LoginPage />} />

        <Route
          path="/login"
          element={
            isAuthenticated ? (
              <Navigate replace to="/dashboard" />
            ) : (
              <LoginPage />
            )
          }
        />

        <Route
          path="/dashboard"
          element={
            isAuthenticated ? (
              <DashboardPage />
            ) : (
              <Navigate replace to="/login" />
            )
          }
        />

        <Route
          path="/upload"
          element={
            isAuthenticated ? (
              <UploadPage />
            ) : (
              <Navigate replace to="/login" />
            )
          }
        />

        <Route
          path="/operations"
          element={
            isAuthenticated ? (
              <OperationsPage />
            ) : (
              <Navigate replace to="/login" />
            )
          }
        />
      </Routes>
    </PageShell>
  );
}

export default App;
