import React, { useEffect, useState } from "react";
import { AnalyzerCard } from "../components/AnalyzerCard";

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

interface RecentSample {
  id: string;
  sample_id: string;
  patient_id: string | null;
  received_at: string;
  analyzer_id: string;
}

/**
 * Dashboard — shows all analyzer status cards + recent samples feed via API polling.
 */
export const Dashboard: React.FC = () => {
  const [analyzers, setAnalyzers] = useState<Analyzer[]>([]);
  const [recentSamples, setRecentSamples] = useState<RecentSample[]>([]);
  const [loading, setLoading] = useState(true);

  // ── Fetch analyzers from REST API ──────────────────────────────
  const fetchAnalyzers = async () => {
    try {
      const res = await fetch(`${API_BASE}/analyzers/`);
      if (res.ok) setAnalyzers(await res.json());
    } catch (e) {
      console.error("Failed to fetch analyzers", e);
    }
  };

  // ── Fetch recent samples from REST API ─────────────────────────
  const fetchRecentSamples = async () => {
    try {
      const res = await fetch(`${API_BASE}/samples/?limit=10`);
      if (res.ok) setRecentSamples(await res.json());
    } catch (e) {
      console.error("Failed to fetch samples", e);
    }
  };

  useEffect(() => {
    const initFetch = async () => {
      await Promise.all([fetchAnalyzers(), fetchRecentSamples()]);
      setLoading(false);
    };
    initFetch();

    // ── Polling for live updates ────────────────────────────────
    const intervalId = setInterval(() => {
      fetchAnalyzers();
      fetchRecentSamples();
    }, 3000);

    return () => clearInterval(intervalId);
  }, []);

  const onlineCount  = analyzers.filter(a => a.status === "online").length;
  const offlineCount = analyzers.filter(a => a.status === "offline").length;
  const errorCount   = analyzers.filter(a => a.status === "error").length;

  if (loading) {
    return (
      <div className="loading-state">
        <div className="spinner" />
        <span>Loading dashboard...</span>
      </div>
    );
  }

  return (
    <div>
      {/* Page header */}
      <div className="page-header">
        <div>
          <h1 className="page-title">Lab Analyzer Dashboard</h1>
          <p className="page-subtitle">
            Real-time status for all connected analyzers (SQLite)
          </p>
        </div>
        <button className="btn btn-ghost" onClick={() => { fetchAnalyzers(); fetchRecentSamples(); }} style={{ fontSize: "0.8125rem" }}>
          ↺ Refresh
        </button>
      </div>

      {/* Summary stats */}
      <div className="grid-4" style={{ marginBottom: "1.5rem" }}>
        <StatCard label="Total Analyzers" value={analyzers.length} color="var(--accent-blue)" />
        <StatCard label="Online"  value={onlineCount}  color="var(--status-online)" />
        <StatCard label="Offline" value={offlineCount} color="var(--status-offline)" />
        <StatCard label="Error"   value={errorCount}   color="var(--status-error)" />
      </div>

      {/* Analyzer grid */}
      <h2 style={{ color: "var(--text-secondary)", marginBottom: "1rem", fontWeight: 600, letterSpacing: "0.05em", textTransform: "uppercase", fontSize: "0.75rem" }}>
        Analyzers
      </h2>

      {analyzers.length === 0 ? (
        <div className="empty-state card">
          <h3>No analyzers configured</h3>
          <p>Register an analyzer via <code>POST /analyzers</code> or the config.yaml file.</p>
        </div>
      ) : (
        <div className="grid-3" style={{ marginBottom: "2rem" }}>
          {analyzers.map(a => (
            <AnalyzerCard key={a.id} analyzer={a} onReconnect={fetchAnalyzers} />
          ))}
        </div>
      )}

      {/* Recent samples live feed */}
      <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", marginBottom: "1rem" }}>
        <h2 style={{ fontSize: "0.75rem", fontWeight: 600, color: "var(--text-secondary)", textTransform: "uppercase", letterSpacing: "0.05em" }}>
          Recent Samples
        </h2>
        <span
          style={{
            width: 8, height: 8, borderRadius: "50%",
            background: "var(--accent-green)",
            boxShadow: "0 0 8px var(--accent-green)",
            animation: "pulse-green 2s infinite",
          }}
        />
        <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Live Polling (3s)</span>
      </div>

      {recentSamples.length === 0 ? (
        <div className="card empty-state">
          <p>No samples received yet. Start the mock simulator to test the pipeline.</p>
          <code style={{ display: "block", marginTop: "0.75rem", color: "var(--accent-cyan)", background: "rgba(0,0,0,0.3)", padding: "0.5rem 1rem", borderRadius: "4px" }}>
            python mock_analyzer_simulator.py --protocol astm
          </code>
        </div>
      ) : (
        <div className="card" style={{ padding: "0" }}>
          <div className="table-wrapper" style={{ border: "none", borderRadius: "var(--radius-lg)" }}>
            <table>
              <thead>
                <tr>
                  <th>Sample ID</th>
                  <th>Patient ID</th>
                  <th>Received</th>
                  <th>Analyzer</th>
                </tr>
              </thead>
              <tbody>
                {recentSamples.map(s => (
                  <tr key={s.id}>
                    <td className="font-mono" style={{ color: "var(--accent-cyan)" }}>{s.sample_id}</td>
                    <td>{s.patient_id || <span className="text-muted">—</span>}</td>
                    <td className="text-muted">{new Date(s.received_at).toLocaleString()}</td>
                    <td className="text-muted font-mono" style={{ fontSize: "0.75rem" }}>
                      {s.analyzer_id.slice(0, 8)}...
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};

const StatCard = ({ label, value, color }: { label: string; value: number; color: string }) => (
  <div className="card" style={{ padding: "1.25rem" }}>
    <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.05em", marginBottom: "0.5rem" }}>
      {label}
    </div>
    <div style={{ fontSize: "2rem", fontWeight: 700, color, fontFamily: "'JetBrains Mono', monospace" }}>
      {value}
    </div>
  </div>
);
