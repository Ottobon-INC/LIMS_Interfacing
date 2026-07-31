import React from 'react';
import { API_BASE } from "../lib/api";

interface Analyzer {
  id: string;
  name: string;
  model: string;
  vendor: string;
  ip_address: string;
  port: number;
  connection_mode: string;
  protocol_type: string;
  status: string;
  lab_id: string;
}

interface AnalyzerCardProps {
  analyzer: Analyzer;
  onReconnect?: (id: string) => void;
}

const statusLabel: Record<string, string> = {
  online:  "Online",
  offline: "Offline",
  error:   "Error",
};

const protocolLabel: Record<string, string> = {
  astm: "ASTM E1394",
  hl7:  "HL7 MLLP",
  raw:  "Raw Capture",
};

/**
 * Compact card displaying analyzer connection status and key metadata.
 */
export const AnalyzerCard: React.FC<AnalyzerCardProps> = ({ analyzer, onReconnect }) => {
  const [reconnecting, setReconnecting] = React.useState(false);

  const handleReconnect = async () => {
    setReconnecting(true);
    try {
      await fetch(`${API_BASE}/analyzers/${analyzer.id}/reconnect`, { method: "POST" });
    } catch (e) {
      console.error("Reconnect failed", e);
    } finally {
      setTimeout(() => setReconnecting(false), 2000);
    }
    onReconnect?.(analyzer.id);
  };

  return (
    <div className="card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2" style={{ minWidth: 0 }}>
          <span className={`status-dot ${analyzer.status}`} />
          <span className="font-semibold truncate" style={{ fontSize: "0.9375rem" }}>
            {analyzer.name}
          </span>
        </div>
        <span
          style={{
            fontSize: "0.75rem",
            color: analyzer.status === "online" ? "var(--status-online)"
              : analyzer.status === "error" ? "var(--status-error)"
              : "var(--text-muted)",
            fontWeight: 600,
            whiteSpace: "nowrap",
          }}
        >
          {statusLabel[analyzer.status] || analyzer.status}
        </span>
      </div>

      {/* Metadata grid */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: "0.5rem 1rem",
          fontSize: "0.8125rem",
        }}
      >
        <MetaRow label="Model" value={analyzer.model} />
        <MetaRow label="Vendor" value={analyzer.vendor} />
        <MetaRow label="Address" value={`${analyzer.ip_address}:${analyzer.port}`} mono />
        <MetaRow label="Mode" value={analyzer.connection_mode} />
        <MetaRow label="Protocol" value={protocolLabel[analyzer.protocol_type] || analyzer.protocol_type} />
      </div>

      {/* Actions */}
      <div className="flex gap-2" style={{ marginTop: "auto" }}>
        <button
          className="btn btn-ghost"
          style={{ fontSize: "0.8125rem", padding: "0.375rem 0.75rem" }}
          onClick={handleReconnect}
          disabled={reconnecting}
        >
          {reconnecting ? "Reconnecting..." : "↺ Reconnect"}
        </button>
        {analyzer.protocol_type === "raw" && (
          <span
            style={{
              fontSize: "0.7rem",
              color: "var(--accent-yellow)",
              background: "rgba(251,191,36,0.08)",
              border: "1px solid rgba(251,191,36,0.2)",
              padding: "0.25rem 0.6rem",
              borderRadius: "99px",
              display: "flex",
              alignItems: "center",
            }}
          >
            Capture Mode
          </span>
        )}
      </div>
    </div>
  );
};

const MetaRow = ({ label, value, mono }: { label: string; value: string; mono?: boolean }) => (
  <div>
    <div style={{ color: "var(--text-muted)", fontSize: "0.7rem", textTransform: "uppercase", letterSpacing: "0.05em" }}>
      {label}
    </div>
    <div
      style={{
        color: "var(--text-primary)",
        fontFamily: mono ? "'JetBrains Mono', monospace" : "inherit",
        marginTop: "0.125rem",
      }}
    >
      {value}
    </div>
  </div>
);
