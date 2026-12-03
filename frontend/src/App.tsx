import type { ReactElement } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import AppShell from "./components/AppShell";
import { useAuth } from "./hooks/useAuth";
import LoginPage from "./pages/LoginPage";
import AssistantPage from "./pages/AssistantPage";
import ChatPage from "./pages/ChatPage";
import KnowledgePage from "./pages/KnowledgePage";
import AnalyticsPage from "./pages/AnalyticsPage";
import AgentsPage from "./pages/AgentsPage";
import ProfilePage from "./pages/ProfilePage";
import SettingsPage from "./pages/SettingsPage";
import ConnectionsPage from "./pages/ConnectionsPage";
import TeamPage from "./pages/TeamPage";

import IntelligencePage from "./pages/IntelligencePage";
import PublicProductPage from "./pages/PublicProductPage";
import WeatherPage from "./pages/WeatherPage";

function Guard({ children }: { children: ReactElement }) {
  const { isAuthenticated } = useAuth();
  return isAuthenticated ? children : <Navigate replace to="/login" />;
}

export default function App() {
  const { isAuthenticated } = useAuth();
  return (
    <Routes>
      <Route path="/product" element={<PublicProductPage />} />
      <Route path="/login" element={isAuthenticated ? <Navigate replace to="/assistant" /> : <LoginPage />} />
      <Route element={<Guard><AppShell /></Guard>}>
        <Route path="/assistant" element={<AssistantPage />} />
        <Route path="/assistant/:agentId" element={<ChatPage />} />
        <Route path="/knowledge" element={<KnowledgePage />} />
        <Route path="/weather" element={<WeatherPage />} />
        <Route path="/analytics" element={<AnalyticsPage />} />
        <Route path="/agents" element={<AgentsPage />} />
        <Route path="/agent-builder" element={<Navigate replace to="/connected-reports" />} />
        <Route path="/connected-reports" element={<Navigate replace to="/analytics" />} />
        <Route path="/connections" element={<ConnectionsPage />} />
        <Route path="/intelligence" element={<IntelligencePage />} />
        <Route path="/team" element={<TeamPage />} />
        <Route path="/history" element={<Navigate replace to="/assistant" />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/settings" element={<SettingsPage />} />
        <Route path="/dashboard" element={<Navigate replace to="/knowledge" />} />
        <Route path="/upload" element={<Navigate replace to="/knowledge" />} />
      </Route>
      <Route path="*" element={<Navigate replace to={isAuthenticated ? "/assistant" : "/login"} />} />
    </Routes>
  );
}
