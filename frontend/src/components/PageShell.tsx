import type { PropsWithChildren } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

export default function PageShell({ children }: PropsWithChildren) {
  const navigate = useNavigate();
  const location = useLocation();
  const { isAuthenticated, logout } = useAuth();
  const isLoginPage = location.pathname === "/login";

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  const navStyle = (isActive: boolean) => ({
    fontFamily: "'DM Sans', sans-serif",
    fontWeight: 500,
    fontSize: "0.85rem",
    letterSpacing: "0.01em",
    color: isActive ? "white" : "var(--text-secondary)",
    padding: "6px 14px",
    borderRadius: "8px",
    border: `1px solid ${isActive ? "rgba(108,99,255,0.35)" : "transparent"}`,
    background: isActive ? "rgba(108,99,255,0.15)" : "transparent",
    textDecoration: "none",
    display: "flex",
    alignItems: "center",
    gap: "6px",
    transition: "all 0.2s",
  });

  return (
    <div
      style={{
        minHeight: "100vh",
        background: "var(--bg-base)",
        position: "relative",
        overflow: "hidden",
      }}
    >
      {/* Ambient orbs */}
      <div
        style={{
          position: "fixed",
          width: "700px",
          height: "700px",
          borderRadius: "50%",
          background:
            "radial-gradient(circle, rgba(108,99,255,0.07) 0%, transparent 70%)",
          top: "-250px",
          right: "-250px",
          pointerEvents: "none",
          zIndex: 0,
        }}
      />
      <div
        style={{
          position: "fixed",
          width: "500px",
          height: "500px",
          borderRadius: "50%",
          background:
            "radial-gradient(circle, rgba(0,212,170,0.05) 0%, transparent 70%)",
          bottom: "-150px",
          left: "-150px",
          pointerEvents: "none",
          zIndex: 0,
        }}
      />

      {/* Header */}
      <header
        style={{
          borderBottom: "1px solid rgba(255,255,255,0.06)",
          background: "rgba(10,10,15,0.88)",
          backdropFilter: "blur(20px)",
          WebkitBackdropFilter: "blur(20px)",
          position: "sticky",
          top: 0,
          zIndex: 50,
        }}
      >
        <div
          style={{
            maxWidth: "1200px",
            margin: "0 auto",
            padding: "0 2rem",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            height: "64px",
          }}
        >
          {/* Logo */}
          <div style={{ display: "flex", alignItems: "center", gap: "12px" }}>
            <div
              style={{
                width: "34px",
                height: "34px",
                borderRadius: "10px",
                background: "white",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                boxShadow: "0 0 20px rgba(108,99,255,0.4)",
                flexShrink: 0,
              }}
            >
              <img
                src="/116501985.png"
                alt="Logo"
                width={18}
                height={18}
                style={{ display: "block", objectFit: "contain" }}
              />
            </div>
            <span
              style={{
                fontFamily: "'Syne', sans-serif",
                fontWeight: 400,
                fontSize: "1rem",
                letterSpacing: "-0.01em",
                color: "var(--text-primary)",
              }}
            >
              AdminPortal
            </span>
            <span
              style={{
                fontSize: "0.65rem",
                fontWeight: 400,
                letterSpacing: "0.08em",
                background: "var(--accent-soft)",
                color: "var(--accent-primary)",
                border: "1px solid rgba(108,99,255,0.25)",
                padding: "2px 7px",
                borderRadius: "20px",
                textTransform: "uppercase" as const,
              }}
            >
              v2
            </span>
          </div>

          {/* Nav */}
          <nav style={{ display: "flex", alignItems: "center", gap: "4px" }}>
            {isAuthenticated ? (
              <>
                {/* Status dot */}
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "7px",
                    padding: "5px 12px",
                    borderRadius: "8px",
                    background: "rgba(0,212,170,0.08)",
                    border: "1px solid rgba(0,212,170,0.15)",
                    marginRight: "8px",
                  }}
                >
                  <div
                    style={{
                      width: "7px",
                      height: "7px",
                      borderRadius: "50%",
                      background: "var(--success)",
                      boxShadow: "0 0 6px var(--success)",
                      animation: "pulse-dot 2s ease infinite",
                    }}
                  />
                  <span
                    style={{
                      fontSize: "0.75rem",
                      color: "var(--success)",
                      fontWeight: 500,
                    }}
                  >
                    Online
                  </span>
                </div>

                <NavLink
                  to="/dashboard"
                  style={({ isActive }) => navStyle(isActive)}
                >
                  <img
                    src="/116501985.png"
                    alt="Logo"
                    width={18}
                    height={18}
                    style={{ display: "block", objectFit: "contain" }}
                  />
                  Dashboard
                </NavLink>

                <NavLink
                  to="/upload"
                  style={({ isActive }) => navStyle(isActive)}
                >
                  <svg
                    width="14"
                    height="14"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                    <polyline points="17 8 12 3 7 8" />
                    <line x1="12" y1="3" x2="12" y2="15" />
                  </svg>
                  Upload
                </NavLink>

                <NavLink
                  to="/operations"
                  style={({ isActive }) => navStyle(isActive)}
                >
                  <svg
                    width="14"
                    height="14"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <circle cx="12" cy="12" r="3" />
                    <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82L4.21 7.2a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.01A1.65 1.65 0 0 0 10 3.26V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.01a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.01a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
                  </svg>
                  Operations
                </NavLink>

                <button
                  onClick={handleLogout}
                  style={{
                    fontFamily: "'DM Sans', sans-serif",
                    fontWeight: 500,
                    fontSize: "0.85rem",
                    color: "var(--text-secondary)",
                    padding: "6px 14px",
                    borderRadius: "8px",
                    border: "1px solid transparent",
                    background: "transparent",
                    cursor: "pointer",
                    display: "flex",
                    alignItems: "center",
                    gap: "6px",
                    transition: "all 0.2s",
                    marginLeft: "4px",
                  }}
                  onMouseEnter={(e) => {
                    const b = e.currentTarget as HTMLButtonElement;
                    b.style.color = "var(--error)";
                    b.style.background = "var(--error-soft)";
                    b.style.borderColor = "rgba(255,107,107,0.2)";
                  }}
                  onMouseLeave={(e) => {
                    const b = e.currentTarget as HTMLButtonElement;
                    b.style.color = "var(--text-secondary)";
                    b.style.background = "transparent";
                    b.style.borderColor = "transparent";
                  }}
                >
                  <svg
                    width="14"
                    height="14"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
                    <polyline points="16 17 21 12 16 7" />
                    <line x1="21" y1="12" x2="9" y2="12" />
                  </svg>
                  Sign out
                </button>
              </>
            ) : (
              !isLoginPage && (
                <NavLink
                  to="/login"
                  style={{
                    fontFamily: "'DM Sans', sans-serif",
                    fontWeight: 500,
                    fontSize: "0.85rem",
                    color: "white",
                    padding: "7px 16px",
                    borderRadius: "8px",
                    border: "1px solid rgba(108,99,255,0.35)",
                    background: "rgba(108,99,255,0.15)",
                    textDecoration: "none",
                    transition: "all 0.2s",
                  }}
                >
                  Sign in
                </NavLink>
              )
            )}
          </nav>
        </div>
      </header>

      <main style={{ position: "relative", zIndex: 1 }}>{children}</main>
    </div>
  );
}
