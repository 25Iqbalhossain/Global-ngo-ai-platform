import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth";

type NoteTone = "info" | "error" | "success";

export default function LoginPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [note, setNote] = useState("");
  const [noteTone, setNoteTone] = useState<NoteTone>("info");
  const [focusedField, setFocusedField] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setNote("");

    if (!username.trim() || !password) {
      setNote("Please enter both username and password.");
      setNoteTone("error");
      return;
    }

    setIsSubmitting(true);
    try {
      await login({ username: username.trim(), password });
      setNote("Authentication successful. Redirecting...");
      setNoteTone("success");
      setTimeout(() => navigate("/assistant", { replace: true }), 600);
    } catch (error) {
      const message =
        error instanceof Error
          ? error.message
          : "Login failed. Please try again.";
      setNote(message);
      setNoteTone("error");
    } finally {
      setIsSubmitting(false);
    }
  };

  const inputStyle = (field: string) => ({
    width: "100%",
    background:
      focusedField === field
        ? "rgba(108,99,255,0.07)"
        : "rgba(255,255,255,0.04)",
    border: `1px solid ${focusedField === field ? "rgba(108,99,255,0.5)" : "rgba(255,255,255,0.1)"}`,
    borderRadius: "10px",
    padding: "12px 16px",
    color: "var(--text-primary)",
    fontFamily: "'DM Sans', sans-serif",
    fontSize: "0.95rem",
    outline: "none",
    transition: "all 0.2s",
    boxShadow:
      focusedField === field ? "0 0 0 3px rgba(108,99,255,0.12)" : "none",
  });

  return (
    <div
      style={{
        minHeight: "calc(100vh - 64px)",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "2rem",
      }}
    >
      <div
        style={{ width: "100%", maxWidth: "420px" }}
        className="animate-fade-up"
      >
        {/* Top badge */}
        <div
          style={{
            display: "flex",
            justifyContent: "center",
            marginBottom: "2rem",
          }}
          className="delay-100 animate-fade-up"
        >
          <div
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "8px",
              padding: "6px 14px",
              borderRadius: "20px",
              background: "rgba(108,99,255,0.1)",
              border: "1px solid rgba(108,99,255,0.2)",
              fontSize: "0.78rem",
              color: "var(--accent-primary)",
              fontWeight: 500,
              letterSpacing: "0.04em",
            }}
          >
            <svg
              width="12"
              height="12"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.5"
            >
              <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
              <path d="M7 11V7a5 5 0 0 1 10 0v4" />
            </svg>
            SECURE ACCESS PORTAL
          </div>
        </div>

        {/* Card */}
        <div
          style={{
            background: "var(--bg-card)",
            border: "1px solid rgba(255,255,255,0.08)",
            borderRadius: "20px",
            padding: "2.5rem",
            position: "relative",
            overflow: "hidden",
          }}
          className="delay-200 animate-fade-up"
        >
          {/* Card inner glow */}
          <div
            style={{
              position: "absolute",
              top: 0,
              left: 0,
              right: 0,
              height: "1px",
              background:
                "linear-gradient(90deg, transparent, rgba(108,99,255,0.6), transparent)",
            }}
          />

          <div style={{ marginBottom: "2rem" }}>
            <h1
              style={{
                fontFamily: "'Sora', sans-serif",
                fontWeight: 400,
                fontSize: "1.75rem",
                margin: "0 0 8px 0",
                color: "var(--text-primary)",
                letterSpacing: "-0.03em",
              }}
            >
              Welcome back — NGOAB Knowledge Assistant Admin Panel
            </h1>
            <p
              style={{
                margin: 0,
                fontSize: "0.9rem",
                color: "var(--text-secondary)",
                lineHeight: 1.6,
              }}
            >
              Sign in to your admin dashboard to continue.
            </p>
          </div>

          <form
            onSubmit={handleSubmit}
            style={{ display: "flex", flexDirection: "column", gap: "20px" }}
          >
            {/* Username */}
            <div>
              <label
                style={{
                  display: "block",
                  marginBottom: "8px",
                  fontSize: "0.82rem",
                  fontWeight: 500,
                  color: "var(--text-secondary)",
                  letterSpacing: "0.02em",
                }}
              >
                USERNAME
              </label>
              <div style={{ position: "relative" }}>
                <div
                  style={{
                    position: "absolute",
                    left: "14px",
                    top: "50%",
                    transform: "translateY(-50%)",
                    color:
                      focusedField === "username"
                        ? "var(--accent-primary)"
                        : "var(--text-muted)",
                    transition: "color 0.2s",
                    pointerEvents: "none",
                  }}
                >
                  <svg
                    width="16"
                    height="16"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                  >
                    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
                    <circle cx="12" cy="7" r="4" />
                  </svg>
                </div>
                <input
                  style={{ ...inputStyle("username"), paddingLeft: "42px" }}
                  disabled={isSubmitting}
                  onChange={(e) => setUsername(e.target.value)}
                  onFocus={() => setFocusedField("username")}
                  onBlur={() => setFocusedField(null)}
                  placeholder="Enter username"
                  value={username}
                  autoComplete="username"
                />
              </div>
            </div>

            {/* Password */}
            <div>
              <label
                style={{
                  display: "block",
                  marginBottom: "8px",
                  fontSize: "0.82rem",
                  fontWeight: 500,
                  color: "var(--text-secondary)",
                  letterSpacing: "0.02em",
                }}
              >
                PASSWORD
              </label>
              <div style={{ position: "relative" }}>
                <div
                  style={{
                    position: "absolute",
                    left: "14px",
                    top: "50%",
                    transform: "translateY(-50%)",
                    color:
                      focusedField === "password"
                        ? "var(--accent-primary)"
                        : "var(--text-muted)",
                    transition: "color 0.2s",
                    pointerEvents: "none",
                  }}
                >
                  <svg
                    width="16"
                    height="16"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                  >
                    <rect x="3" y="11" width="18" height="11" rx="2" />
                    <path d="M7 11V7a5 5 0 0 1 10 0v4" />
                  </svg>
                </div>
                <input
                  style={{
                    ...inputStyle("password"),
                    paddingLeft: "42px",
                    paddingRight: "48px",
                  }}
                  disabled={isSubmitting}
                  onChange={(e) => setPassword(e.target.value)}
                  onFocus={() => setFocusedField("password")}
                  onBlur={() => setFocusedField(null)}
                  placeholder="••••••••"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  autoComplete="current-password"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  style={{
                    position: "absolute",
                    right: "12px",
                    top: "50%",
                    transform: "translateY(-50%)",
                    background: "none",
                    border: "none",
                    cursor: "pointer",
                    color: "var(--text-muted)",
                    padding: "4px",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    transition: "color 0.2s",
                  }}
                  onMouseEnter={(e) =>
                    (e.currentTarget.style.color = "var(--text-primary)")
                  }
                  onMouseLeave={(e) =>
                    (e.currentTarget.style.color = "var(--text-muted)")
                  }
                >
                  {showPassword ? (
                    <svg
                      width="16"
                      height="16"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                    >
                      <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94" />
                      <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19" />
                      <line x1="1" y1="1" x2="23" y2="23" />
                    </svg>
                  ) : (
                    <svg
                      width="16"
                      height="16"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                    >
                      <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
                      <circle cx="12" cy="12" r="3" />
                    </svg>
                  )}
                </button>
              </div>
            </div>

            {/* Submit */}
            <button
              type="submit"
              disabled={isSubmitting}
              style={{
                width: "100%",
                padding: "13px",
                background: isSubmitting
                  ? "rgba(108,99,255,0.4)"
                  : "linear-gradient(135deg, #6c63ff 0%, #8b5cf6 100%)",
                border: "none",
                borderRadius: "10px",
                color: "white",
                fontFamily: "'Sora', sans-serif",
                fontWeight: 600,
                fontSize: "0.95rem",
                letterSpacing: "0.02em",
                cursor: isSubmitting ? "not-allowed" : "pointer",
                transition: "all 0.3s",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                gap: "10px",
                boxShadow: isSubmitting
                  ? "none"
                  : "0 4px 20px rgba(108,99,255,0.35)",
                marginTop: "4px",
              }}
              onMouseEnter={(e) => {
                if (!isSubmitting) {
                  (e.currentTarget as HTMLButtonElement).style.transform =
                    "translateY(-1px)";
                  (e.currentTarget as HTMLButtonElement).style.boxShadow =
                    "0 8px 28px rgba(108,99,255,0.5)";
                }
              }}
              onMouseLeave={(e) => {
                (e.currentTarget as HTMLButtonElement).style.transform =
                  "translateY(0)";
                (e.currentTarget as HTMLButtonElement).style.boxShadow =
                  "0 4px 20px rgba(108,99,255,0.35)";
              }}
            >
              {isSubmitting ? (
                <>
                  <div
                    style={{
                      width: "16px",
                      height: "16px",
                      border: "2px solid rgba(255,255,255,0.3)",
                      borderTopColor: "white",
                      borderRadius: "50%",
                      animation: "spin-slow 0.7s linear infinite",
                    }}
                  />
                  Authenticating...
                </>
              ) : (
                <>
                  Sign In
                  <svg
                    width="16"
                    height="16"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.5"
                  >
                    <line x1="5" y1="12" x2="19" y2="12" />
                    <polyline points="12 5 19 12 12 19" />
                  </svg>
                </>
              )}
            </button>
          </form>

          {/* Note */}
          {note && (
            <div
              className="animate-fade-in"
              style={{
                marginTop: "20px",
                padding: "12px 16px",
                borderRadius: "10px",
                display: "flex",
                alignItems: "flex-start",
                gap: "10px",
                background:
                  noteTone === "error"
                    ? "rgba(255,107,107,0.1)"
                    : noteTone === "success"
                      ? "rgba(0,212,170,0.1)"
                      : "rgba(108,99,255,0.1)",
                border: `1px solid ${noteTone === "error" ? "rgba(255,107,107,0.25)" : noteTone === "success" ? "rgba(0,212,170,0.25)" : "rgba(108,99,255,0.25)"}`,
              }}
            >
              {noteTone === "error" ? (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#ff6b6b"
                  strokeWidth="2"
                  style={{ flexShrink: 0, marginTop: "1px" }}
                >
                  <circle cx="12" cy="12" r="10" />
                  <line x1="15" y1="9" x2="9" y2="15" />
                  <line x1="9" y1="9" x2="15" y2="15" />
                </svg>
              ) : noteTone === "success" ? (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#00d4aa"
                  strokeWidth="2.5"
                  style={{ flexShrink: 0, marginTop: "1px" }}
                >
                  <polyline points="20 6 9 17 4 12" />
                </svg>
              ) : (
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="#6c63ff"
                  strokeWidth="2"
                  style={{ flexShrink: 0, marginTop: "1px" }}
                >
                  <circle cx="12" cy="12" r="10" />
                  <line x1="12" y1="8" x2="12" y2="12" />
                  <line x1="12" y1="16" x2="12.01" y2="16" />
                </svg>
              )}
              <p
                style={{
                  margin: 0,
                  fontSize: "0.85rem",
                  lineHeight: 1.5,
                  color:
                    noteTone === "error"
                      ? "#ff6b6b"
                      : noteTone === "success"
                        ? "#00d4aa"
                        : "#9b8fff",
                }}
              >
                {note}
              </p>
            </div>
          )}
        </div>

        {/* Footer hint */}
        <p
          style={{
            textAlign: "center",
            marginTop: "1.5rem",
            fontSize: "0.78rem",
            color: "var(--text-muted)",
          }}
          className="delay-300 animate-fade-up"
        >
          Protected area — authorized personnel only
        </p>
      </div>
    </div>
  );
}
