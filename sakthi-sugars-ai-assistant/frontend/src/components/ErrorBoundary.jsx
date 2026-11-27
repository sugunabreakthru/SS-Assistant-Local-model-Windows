import React from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error("ErrorBoundary caught an unhandled error:", error, errorInfo);
  }

  handleReset = () => {
    try {
      localStorage.removeItem("sakthi_ai_current_session");
    } catch {}
    this.setState({ hasError: false, error: null });
    window.location.reload();
  };

  render() {
    if (this.state.hasError) {
      return (
        <div
          style={{
            minHeight: "100vh",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            backgroundColor: "#f8fafc",
            fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
            padding: "20px",
          }}
        >
          <div
            style={{
              maxWidth: "520px",
              width: "100%",
              backgroundColor: "#ffffff",
              borderRadius: "16px",
              padding: "36px 32px",
              boxShadow: "0 10px 25px -5px rgba(0, 0, 0, 0.08), 0 8px 10px -6px rgba(0, 0, 0, 0.05)",
              border: "1px solid #e2e8f0",
              textAlign: "center",
            }}
          >
            <div
              style={{
                width: "56px",
                height: "56px",
                borderRadius: "50%",
                backgroundColor: "#fee2e2",
                color: "#ef4444",
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                marginBottom: "16px",
              }}
            >
              <AlertTriangle size={28} />
            </div>
            <h2 style={{ fontSize: "20px", fontWeight: "700", color: "#1e293b", margin: "0 0 8px" }}>
              Application Render Error
            </h2>
            <p style={{ fontSize: "14px", color: "#64748b", margin: "0 0 20px", lineHeight: "1.5" }}>
              An unexpected error occurred while rendering the interface.
            </p>
            {this.state.error?.message && (
              <div
                style={{
                  backgroundColor: "#fef2f2",
                  borderRadius: "8px",
                  padding: "12px 14px",
                  fontSize: "12.5px",
                  fontFamily: "monospace",
                  color: "#b91c1c",
                  textAlign: "left",
                  marginBottom: "24px",
                  wordBreak: "break-word",
                  border: "1px solid #fecaca",
                }}
              >
                {this.state.error.message}
              </div>
            )}
            <button
              onClick={this.handleReset}
              style={{
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                gap: "8px",
                backgroundColor: "#f97316",
                color: "#ffffff",
                border: "none",
                borderRadius: "8px",
                padding: "11px 22px",
                fontSize: "14px",
                fontWeight: "600",
                cursor: "pointer",
                boxShadow: "0 2px 6px rgba(249, 115, 22, 0.35)",
              }}
            >
              <RefreshCw size={15} />
              <span>Reload Assistant</span>
            </button>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
