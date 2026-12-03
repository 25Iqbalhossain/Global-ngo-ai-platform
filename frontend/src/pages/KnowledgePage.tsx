import { Link } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";
import UploadPage from "./UploadPage";
import DashboardPage from "./DashboardPage";
import { PageHead } from "../components/ui";

export default function KnowledgePage() {
  const { can } = useAuth();
  return (
    <div className="page">
      <PageHead title="Knowledge Base" sub="Documents the Knowledge Agent answers from."
        right={can("knowledge:query") ? <Link className="btn primary" to="/assistant/knowledge">Ask the Knowledge Agent</Link> : undefined} />
      {can("knowledge:manage") ? <UploadPage /> : <div className="notice">Uploading documents requires the admin role.</div>}
      <div style={{ marginTop: 24 }}><DashboardPage /></div>
    </div>
  );
}
